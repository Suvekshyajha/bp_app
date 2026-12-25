// A line face for a mood of 1 (very low) to 5 (great), in the colour of the text beside it. The words are the
// caller's: this is only the picture.
const MOUTHS = ["M8 17.2c1-2 2.4-3 4-3s3 1 4 3", "M8.5 16.4c1-1 2.2-1.5 3.5-1.5s2.5.5 3.5 1.5", "M8.5 15.6h7", "M8.3 14.6c1 1.2 2.2 1.8 3.7 1.8s2.7-.6 3.7-1.8", "M7.6 13.8h8.8c-.4 2.4-2.1 3.8-4.4 3.8s-4-1.4-4.4-3.8z"];

export function MoodFace({ value }: { value: number }) {
  return (
    <svg className="mood-face" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9.5" />
      {value === 1
        ? <path d="m7.6 9.2 2.6 1.4-2.6 1.2M16.4 9.2l-2.6 1.4 2.6 1.2" />
        : <path d="M9 9.4v.6M15 9.4v.6" strokeWidth="2.2" />}
      <path d={MOUTHS[value - 1]} />
    </svg>
  );
}
