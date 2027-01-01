import katex from "katex";
import "katex/dist/katex.min.css";
import MarkdownIt from "markdown-it";

const markdown = new MarkdownIt({ html: false });
markdown.renderer.rules.image = (tokens, index) => markdown.utils.escapeHtml(tokens[index].content);
// Only verified course citation events may create links in a chat answer.
markdown.renderer.rules.link_open = markdown.renderer.rules.link_close = () => "";

markdown.inline.ruler.before("escape", "math", (state, silent) => {
  if (state.src[state.pos] !== "$" && state.src[state.pos] !== "\\") return false;
  const rest = state.src.slice(state.pos, state.posMax);
  const block = /^(?:\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\])/.exec(rest);
  const inline = !block && /^(?:\$(?!\$)(\S(?:[^$\n]*?\S)?)\$|\\\(([^\n]+?)\\\))/.exec(rest);
  const match = block || inline;
  const text = match && (match[1] ?? match[2]).trim();
  if (!match || !text) return false;
  if (!silent) {
    const token = state.push("math", "", 0);
    token.content = text;
    token.markup = match[0];
    token.block = Boolean(block);
  }
  state.pos += match[0].length;
  return true;
});

markdown.renderer.rules.math = (tokens, index) => {
  const { content, markup, block } = tokens[index];
  try {
    return katex.renderToString(content, { displayMode: block, trust: false, maxSize: 20 });
  } catch {
    return markdown.utils.escapeHtml(markup);
  }
};

export const renderReply = (text: string) => markdown.render(text);
