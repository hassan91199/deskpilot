import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ChatWindow, type Message } from "./ChatWindow";

describe("ChatWindow", () => {
  it("shows a hint and no bubbles when there are no messages yet", () => {
    render(<ChatWindow messages={[]} pending={false} onSend={() => {}} />);

    expect(screen.getByText(/how can i help/i)).toBeInTheDocument();
  });

  it("renders each message in a bubble", () => {
    const messages: Message[] = [
      { role: "user", content: "How do I rotate an API key?" },
      { role: "assistant", content: "From Settings > API Keys." },
    ];
    render(<ChatWindow messages={messages} pending={false} onSend={() => {}} />);

    expect(screen.getByText("How do I rotate an API key?")).toBeInTheDocument();
    expect(screen.getByText("From Settings > API Keys.")).toBeInTheDocument();
  });

  it("shows a thinking indicator while a turn is pending", () => {
    render(<ChatWindow messages={[]} pending={true} onSend={() => {}} />);

    expect(screen.getByText(/deskpilot is thinking/i)).toBeInTheDocument();
  });

  it("sends the trimmed input on button click and clears it", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatWindow messages={[]} pending={false} onSend={onSend} />);

    const input = screen.getByPlaceholderText(/ask deskpilot/i);
    await user.type(input, "  When does my plan renew?  ");
    await user.click(screen.getByRole("button", { name: /send/i }));

    expect(onSend).toHaveBeenCalledWith("When does my plan renew?");
    expect(input).toHaveValue("");
  });

  it("sends on Enter as well as on click", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatWindow messages={[]} pending={false} onSend={onSend} />);

    await user.type(screen.getByPlaceholderText(/ask deskpilot/i), "hello{Enter}");

    expect(onSend).toHaveBeenCalledWith("hello");
  });

  it("does not send an empty or whitespace-only message", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatWindow messages={[]} pending={false} onSend={onSend} />);

    await user.type(screen.getByPlaceholderText(/ask deskpilot/i), "   {Enter}");
    await user.click(screen.getByRole("button", { name: /send/i }));

    expect(onSend).not.toHaveBeenCalled();
  });

  it("opens with a plain greeting and no suggested questions", () => {
    render(<ChatWindow messages={[]} pending={false} onSend={() => {}} />);

    expect(screen.getByText(/how can i help/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "What plan am I on?" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /rotate an api key/i })).not.toBeInTheDocument();
  });

  it("shows a source chip that reveals the doc text when clicked", async () => {
    const user = userEvent.setup();
    const messages: Message[] = [
      {
        role: "assistant",
        content: "From Settings.",
        sources: [{ doc_id: "rotate", doc_title: "Rotating an API Key", text: "Open Settings." }],
      },
    ];
    render(<ChatWindow messages={messages} pending={false} onSend={() => {}} />);
    expect(screen.queryByText("Open Settings.")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Rotating an API Key" }));

    expect(screen.getByText("Open Settings.")).toBeInTheDocument();
  });

  it("shows the pages a PDF source was taken from", async () => {
    const user = userEvent.setup();
    const messages: Message[] = [
      {
        role: "assistant",
        content: "Compute an HMAC.",
        sources: [
          {
            doc_id: "kb-1",
            doc_title: "Webhooks guide",
            text: "Check the HMAC.",
            pages: [2, 3],
          },
          { doc_id: "rotate", doc_title: "Rotating an API Key", text: "Open Settings." },
        ],
      },
    ];
    render(<ChatWindow messages={messages} pending={false} onSend={() => {}} />);

    expect(screen.getByRole("button", { name: "Rotating an API Key" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Webhooks guide (pp. 2, 3)" }));

    expect(screen.getByText("Check the HMAC.")).toBeInTheDocument();
  });

  it("scrolls an opened source into view", async () => {
    const user = userEvent.setup();
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const messages: Message[] = [
      {
        role: "assistant",
        content: "From Settings.",
        sources: [{ doc_id: "rotate", doc_title: "Rotating an API Key", text: "Open Settings." }],
      },
    ];
    render(<ChatWindow messages={messages} pending={false} onSend={() => {}} />);

    await user.click(screen.getByRole("button", { name: "Rotating an API Key" }));

    expect(scrollIntoView).toHaveBeenCalledWith({ block: "nearest" });
  });

  it("scrolls to the newest message", () => {
    const height = vi.spyOn(Element.prototype, "scrollHeight", "get").mockReturnValue(900);
    const messages: Message[] = [{ role: "user", content: "hi" }];
    render(<ChatWindow messages={messages} pending={false} onSend={() => {}} />);

    expect(screen.getByTestId("message-list").scrollTop).toBe(900);
    height.mockRestore();
  });

  it("does not send while a turn is pending", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatWindow messages={[]} pending={true} onSend={onSend} />);

    await user.type(screen.getByPlaceholderText(/ask deskpilot/i), "hello{Enter}");

    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /send/i })).toBeDisabled();
  });
});
