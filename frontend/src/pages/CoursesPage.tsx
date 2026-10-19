import { useEffect, useState } from "react";
import { Link } from "react-router";

import { api, type Course } from "../api";
import { useAccount } from "../account";
import { ShareCourse, SharedWithYou } from "../components/Sharing";
import { ago, lessons, mapName } from "../lib/wording";
import "../styles/courses.css";

const STATUS_NOTES: Partial<Record<Course["status"], string>> = {
  generating: "Drawing the map…",
  draft: "Map ready to review",
  failed: "The map couldn't be drawn",
};

/** "My courses" (TECH_SPEC D39): every map, where you are in it, and a way to let one go. */
export default function CoursesPage() {
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.courses().then(setCourses, (err: Error) => setError(err.message));
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!courses) return <p className="muted">Loading…</p>;

  return (
    <div className="courses">
      <div className="courses-header">
        <h1>My courses</h1>
        <Link to="/" className="button-link">
          + Start a new one
        </Link>
      </div>
      <SharedWithYou />
      {courses.length === 0 && (
        <p className="card muted">
          No courses yet. <Link to="/">Start one</Link>: tell us what you want to learn.
        </p>
      )}
      {courses.map((course) => (
        <CourseCard
          key={course.id}
          course={course}
          onDeleted={() => setCourses(courses.filter((c) => c.id !== course.id))}
        />
      ))}
    </div>
  );
}

function CourseCard({ course, onDeleted }: { course: Course; onDeleted: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const [sharing, setSharing] = useState(false);
  const signedIn = useAccount().me?.signed_in ?? false; // sharing needs an account (D60)
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const percent = course.concepts ? Math.round((course.learned / course.concepts) * 100) : 0;
  const name = mapName(course);

  async function remove() {
    setDeleting(true);
    try {
      await api.deleteCurriculum(course.id);
      onDeleted();
    } catch (err) {
      setError((err as Error).message);
      setDeleting(false);
    }
  }

  return (
    <article className="card course">
      <div className="course-main">
        <h2>
          <Link to={`/learn/${course.id}`}>{name}</Link>
        </h2>
        {course.topic !== course.title && <p className="muted course-topic">{course.topic}</p>}
        {STATUS_NOTES[course.status] ? (
          <p className="small">{STATUS_NOTES[course.status]}</p>
        ) : (
          <dl className="course-facts small">
            <div>
              <dt>Progress</dt>
              <dd>
                <span className="meter course-meter" aria-hidden>
                  <span style={{ width: `${percent}%` }} />
                </span>{" "}
                {course.learned} of {course.concepts} ideas
              </dd>
            </div>
            {course.current_title && (
              <div>
                <dt>Now</dt>
                <dd>{course.current_title}</dd>
              </div>
            )}
            {course.lessons_to_goal !== null && (
              <div>
                <dt>To your goal</dt>
                <dd>
                  {lessons(course.lessons_to_goal)}
                  {course.recommended_to_goal !== null &&
                    ` (all the essentials: ${lessons(course.recommended_to_goal)})`}
                </dd>
              </div>
            )}
            <div>
              <dt>Last studied</dt>
              <dd>{course.last_studied_at ? ago(course.last_studied_at) : "not yet"}</dd>
            </div>
          </dl>
        )}
      </div>
      <div className="course-actions">
        <Link to={`/learn/${course.id}`} className="button-link">
          {course.last_studied_at ? "Continue" : "Open"}
        </Link>
        {signedIn && !STATUS_NOTES[course.status] && (
          <button type="button" className="link small" onClick={() => setSharing(!sharing)}>
            Share
          </button>
        )}
        {!confirming && (
          <button type="button" className="link small danger" onClick={() => setConfirming(true)}>
            Delete
          </button>
        )}
      </div>
      {sharing && <ShareCourse courseId={course.id} name={name} />}
      {confirming && (
        <div className="course-confirm" role="alertdialog" aria-label={`Delete ${name}?`}>
          <p>
            <strong>Delete “{name}”?</strong> This removes the map and all your progress in it.
            It can't be undone.
          </p>
          <div className="actions">
            <button type="button" className="danger-button" onClick={remove} disabled={deleting}>
              {deleting ? "Deleting…" : "Delete it"}
            </button>
            <button type="button" className="secondary" onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </div>
          {error && <p className="error">{error}</p>}
        </div>
      )}
    </article>
  );
}
