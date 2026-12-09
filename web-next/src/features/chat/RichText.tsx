export function RichText({ text }: { text: string }) {
  const paragraphs = text.split(/\n{2,}/);
  return (
    <>
      {paragraphs.map((paragraph, index) => {
        const lines = paragraph.split("\n");
        if (lines.every((line) => line.startsWith(">"))) {
          return (
            <blockquote key={index}>
              {lines.map((line) => line.replace(/^>\s?/, "")).join("\n")}
            </blockquote>
          );
        }
        return (
          <p key={index}>
            {lines.map((line, lineIndex) => (
              <span key={lineIndex}>
                {lineIndex > 0 && <br />}
                {line.split(/(\*\*[^*]+\*\*)/g).map((part, partIndex) => {
                  if (part.startsWith("**") && part.endsWith("**")) {
                    return <strong key={partIndex}>{part.slice(2, -2)}</strong>;
                  }
                  return <span key={partIndex}>{part}</span>;
                })}
              </span>
            ))}
          </p>
        );
      })}
    </>
  );
}
