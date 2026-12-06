# Operations

Running the deployed app day to day. Where things are: [infrastructure.md](infrastructure.md). Handling learners' requests and problems: [support/](../support/README.md).

## Deploying a change

1. Merge to `main` (CI must pass).
2. Run **Plan** (Actions > Plan > Run workflow) to see what would change.
3. Run **Deploy** with one of:
   - `deploy`: images, infrastructure and web app. The arm64 images build under emulation, except Caddy, which cross-compiles.
   - `infra`: Terraform only, keeping the images already deployed (a few minutes; use it when only `terraform/` changed).
   - `site`: the web app only.

What happens during a deploy (TECH_SPEC D66):
- A rerun for the same commit reuses its images.
- Each service stops its old task before starting the new one, so the API is down for a minute or two:
  - The old API finishes the requests it's working on, for up to two minutes, and takes no new ones.
  - Meanwhile the proxy answers "updating". Learners see a banner, their request waits, and it's sent again when the API is back. What they've typed stays in their browser.
  - A map that was being drawn is drawn again from the start when the new API starts.
- Migrations run when the API starts (`app/migrate.py`, under a lock).
- A build that won't start rolls back to the last one that did.

**From your machine instead:** `deploy/deploy.sh plan|deploy|site`, with the same inputs in `terraform/app/terraform.tfvars` (see the example). It asks before applying. Both use the same state, and Terraform's lock keeps them from running at once.
- Some changes only work from your machine: anything to the GitHub roles (`terraform/bootstrap`), and turning off CloudTrail or GuardDuty. The deploy role's boundary refuses those, so a stolen deploy can't hide.

## Monthly

- Merge Dependabot's pull requests (actions, base images, packages, providers) once CI passes, then deploy. It proposes only patch and minor updates; majors are by hand, one branch each (TECH_SPEC D71).
- Replace the server for the latest OS (below).
- Bump the Postgres image in `terraform/app/ecs.tf` by hand; Dependabot doesn't see it.

## Looking at it

- **Logs:** CloudWatch log groups `/teacher/api`, `/teacher/db` and `/teacher/proxy`, kept 30 days.
  ```bash
  docker compose run --rm aws logs tail /teacher/api --since 1h --follow
  ```
- **A shell on the server:** `docker compose run --rm aws ssm start-session --target <server_id>`. It needs the Session Manager plugin, so the console's EC2 > Connect > Session Manager is easier.
- **Alarms** go to `ALERT_EMAIL` (admin changes, API errors, root sign-ins, GuardDuty, image findings). What each means and what to do: [support/troubleshooting.md](../support/troubleshooting.md#alarms).
- **Feedback and the audit trail:** Admin > Feedback. Working through notes with Claude: [support/README.md](../support/README.md#feedback-notes).

## Backups and recovery

Two kinds (D86): the data disk's **snapshots** (daily, 7 days, same region: the fast way back from a dead disk) and **nightly dumps** (08:00 UTC, 30 days, the `teacher-backups-<account>` bucket in us-west-2, locked against deletion: the way back if the region, the account or the disk's history is lost). The `backup-missed` alarm emails when a day passes without a dump.

- **Run a backup now** (after the first deploy, before a risky change, before a Postgres major upgrade): ECS > Clusters > `teacher` > Tasks > **Run new task**: launch type EC2, task definition `teacher-backup` (latest revision), **Create**. Or in CloudShell: `aws ecs run-task --cluster teacher --task-definition teacher-backup --launch-type EC2`. It takes a minute; its log is `/teacher/backup` and ends `Backed up: <bytes>`.
- **Rehearse a restore** (into a throwaway Postgres 18 on the server; never the live database, never a laptop: it's real learners' data):
  1. EC2 > the server > Connect > **Session Manager**, then `sudo -i` (only root can use the server's credentials) and `df -h /data` (room for the dump and a copy).
  2. The latest dump (`BUCKET=teacher-backups-<account id>`):
     ```bash
     KEY=$(aws s3 ls "s3://$BUCKET/nightly/" --region us-west-2 | tail -1 | awk '{print $4}')
     aws s3 cp "s3://$BUCKET/nightly/$KEY" /data/restore-test.dump --region us-west-2
     ```
  3. A Postgres 18 with no network, its data beside the live database's:
     ```bash
     docker run -d --name restore-test --network none -e POSTGRES_PASSWORD=throwaway -e POSTGRES_DB=app \
       -v /data/restore-test:/var/lib/postgresql postgres:18.6-trixie
     until docker exec restore-test pg_isready -U postgres; do sleep 2; done
     docker cp /data/restore-test.dump restore-test:/tmp/restore.dump
     docker exec restore-test pg_restore -U postgres -d app --no-owner --exit-on-error /tmp/restore.dump
     ```
  4. Compare with the live database (it may have grown a little since the dump):
     ```bash
     COUNTS="select (select count(*) from learners) learners, (select count(*) from curricula) maps, (select version_num from alembic_version) migration"
     docker exec restore-test psql -U postgres -d app -c "$COUNTS"
     docker exec "$(docker ps -q --filter label=com.amazonaws.ecs.container-name=db)" psql -U app -d app -c "$COUNTS"
     ```
  5. Clean up: `docker rm -f restore-test && rm -rf /data/restore-test /data/restore-test.dump`.
- **Restore a dump for real** (the database is lost or wrong, and no snapshot will do): stop the `api` service (desired count 0), run a backup first if the database still works, then on the server copy the dump into the `db` container and `pg_restore -U app -d app --clean --if-exists --no-owner` it, check the counts as above, and start `api` again. The server and the dumps are both Postgres 18 (D93).
- **The Postgres 17 → 18 cutover** (done 2026-11-01, D93; kept as the runbook for the next major version; the API is down for 15–30 minutes). The branch moves the `db` service to Postgres 18, whose files go in `/data/postgres/18/docker`; 17's stay in `/data/postgres/pgdata`, untouched, which is the way back.
  1. On the server (Session Manager, `sudo -i`), note the live counts: `COUNTS` and the `docker exec` line from the rehearsal above, step 4.
  2. Stop the API: ECS > Clusters > `teacher` > Services > `api` > **Update service**, desired tasks `0`. Or in CloudShell: `aws ecs update-service --cluster teacher --service api --desired-count 0`.
  3. **Run a backup now** (above): the final dump, with nothing writing. Wait for `Backed up:` in `/teacher/backup`.
  4. Merge the branch, then **Deploy** with `deploy`. Postgres 18 starts empty; the deploy also starts the API again, which makes empty tables.
  5. Stop the API again, as in step 2.
  6. On the server, load the final dump into a fresh database:
     ```bash
     BUCKET=teacher-backups-<account id>
     KEY=$(aws s3 ls "s3://$BUCKET/nightly/" --region us-west-2 | tail -1 | awk '{print $4}')
     aws s3 cp "s3://$BUCKET/nightly/$KEY" /data/final.dump --region us-west-2
     DB=$(docker ps -q --filter label=com.amazonaws.ecs.container-name=db)
     docker exec "$DB" psql -U app -d postgres -c "select version()"   # 18.x
     docker exec "$DB" dropdb -U app --force app
     docker exec "$DB" createdb -U app app
     docker cp /data/final.dump "$DB":/tmp/final.dump
     docker exec "$DB" pg_restore -U app -d app --no-owner --exit-on-error /tmp/final.dump
     docker exec -u 0 "$DB" rm /tmp/final.dump; rm /data/final.dump   # docker cp made it root's
     ```
  7. The counts again (step 1's command): the same.
  8. Start the API: desired tasks `1`. Sign in; your maps are there; Admin > Usage and cost shows past days.
  9. The next morning: the nightly dump ran, and no `backup-missed` alarm.
  10. A week later, on the server: `rm -rf /data/postgres/pgdata` (17's files).

  **Rollback** (a step fails, or something's wrong soon after): GitHub > the merged pull request > **Revert**, merge that, and **Deploy** with `deploy`. Postgres 17 starts on its untouched files, as they were at step 2; anything written on 18 since is lost. The disk's daily snapshots and the dumps are there too.
- **Restore the database from a snapshot:**
  1. EC2 > Snapshots: create a volume from the snapshot, in the server's availability zone.
  2. Stop the `db` service (desired count 0).
  3. Swap the volumes on the server.
  4. Start the service again.

  Practice this once before you need it.
- **Replace the server** (a newer ECS image, a bigger size): `docker compose run --rm terraform apply -replace=aws_instance.server`. The data disk moves to the new server. OS updates arrive this way, not by patching in place.
- **Rebuild the user pool** (for a setting Cognito can only set at creation): every sign-in is lost, but the app's accounts stay.
  1. Deletion protection must be off first (Cognito console > the pool > Settings).
  2. Each user signs up again and signs in once.
  3. An admin moves their history to the new user from the api container (SSM shell on the server, then `docker exec` into it): `python -m app.accounts.relink <email>` shows what it would do; `--apply` does it.

## Keys and secrets

- **Rotate the SES SMTP key yearly:** `docker compose run --rm terraform apply -replace=aws_iam_access_key.smtp`. The API restarts with the new password. The key only works from the server's address, as `no-reply@`.
- **Rotate a secret:** taint its `random_password` and apply. The services restart with the new value.
  - A new `SECRETS_KEY` makes the keys saved in the dashboard unreadable, so enter them again afterwards.
  - The Postgres password also needs `ALTER USER app PASSWORD ...` in the database, since Postgres only reads it on first start.
- **Model keys:** Admin > Model keys. Saving one replaces the old one at once; nothing to deploy.
