/** A mail as plain text, the way the recipient gets it. */
export function MailText({
  subject,
  text,
}: {
  subject?: string;
  text: string;
}) {
  return (
    <div className="overflow-hidden rounded-lg border">
      {subject !== undefined && (
        <p className="border-b bg-muted/60 px-4 py-2.5 font-medium break-words">
          {subject || "(bez tematu)"}
        </p>
      )}
      <p className="px-4 py-3 leading-relaxed break-words whitespace-pre-wrap">
        {text}
      </p>
    </div>
  );
}
