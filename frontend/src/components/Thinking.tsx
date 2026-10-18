/** The tutor is thinking: three dots that rise in turn (feedback #12; still for reduced motion). */
export default function Thinking() {
  return (
    <p className="bubble tutor typing" role="status" aria-label="The tutor is thinking">
      <span className="dot" />
      <span className="dot" />
      <span className="dot" />
    </p>
  );
}
