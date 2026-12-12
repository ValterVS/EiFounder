import Markdown from "react-markdown";

export function safeLink(url: string) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : "";
  } catch {
    return "";
  }
}

export function FounderMarkdown({ content }: { content: string }) {
  return <div className="founder-markdown">
    <Markdown skipHtml urlTransform={safeLink}
      disallowedElements={["img"]}
      components={{
        a: ({ href, children }) => href
          ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
          : <span>{children}</span>,
      }}
    >{content}</Markdown>
  </div>;
}
