import { Link, Route, Routes } from "react-router";

import DevNoteButton from "./components/DevNoteButton";
import CurriculumPage from "./pages/CurriculumPage";
import HomePage from "./pages/HomePage";

export default function App() {
  return (
    <div className="app">
      <header className="app-header">
        <Link to="/" className="brand">
          {import.meta.env.VITE_APP_NAME}
        </Link>
      </header>
      <main className="app-main">
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/learn/:id" element={<CurriculumPage />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
      <DevNoteButton />
    </div>
  );
}
