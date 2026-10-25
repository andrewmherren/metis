/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_APP_NAME: string;
  readonly VITE_APP_VERSION?: string; // the commit it was built from (deploy/deploy.sh); unset: dev
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
