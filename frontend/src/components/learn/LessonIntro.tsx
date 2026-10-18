import type { Lesson } from "../../api";
import { CitedText } from "../Citations";

/** The lesson's own text: what it bridges, the explanation, the example, new terms. */
export default function LessonIntro({
  lesson,
  titles,
  onGap,
}: {
  lesson: Lesson;
  titles: Map<string, string>;
  onGap?: (key: string) => void;
}) {
  return (
    <>
      {lesson.gaps.length > 0 && onGap && (
        <p className="note small">
          This builds on ideas you haven't covered yet:{" "}
          {lesson.gaps.map((key, i) => (
            <span key={key}>
              {i > 0 && ", "}
              <button className="link" onClick={() => onGap(key)}>
                {titles.get(key)}
              </button>
            </span>
          ))}
          . We'll explain what you need as we go, or you can learn one of them first.
        </p>
      )}
      {lesson.explanation && (
        <>
          <p className="explanation">
            <CitedText text={lesson.explanation} sources={lesson.sources} />
          </p>
          <p className="example">
            <strong>Example: </strong>
            <CitedText text={lesson.example ?? ""} sources={lesson.sources} />
          </p>
          {lesson.new_terms.length > 0 && (
            <p className="muted small">New terms: {lesson.new_terms.join(", ")}</p>
          )}
        </>
      )}
    </>
  );
}
