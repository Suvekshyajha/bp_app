import { useModal } from "../hooks/useModal";

// What happens to a message, in full. The line under the message box leads here.
export function PrivacyNote({ onClose }: { onClose: () => void }) {
  const box = useModal();

  return (
    <dialog
      ref={box}
      className="confirm-window"
      aria-labelledby="privacy-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h2 id="privacy-title">How your messages are used</h2>
      <p>Messages are stored encrypted. To write a reply they are sent to outside AI services (such as Groq and Google).</p>
      <p>What you wrote may be recalled in your other chats. “Forget” on a question stops that. Facts you approved are listed under “What the AI remembers”.</p>
      <p>Sources are shown as context, not as verified facts. Nobody monitors chats for emergencies.</p>
      <div className="confirm-buttons">
        <button type="button" className="primary-button" onClick={onClose}>Close</button>
      </div>
    </dialog>
  );
}
