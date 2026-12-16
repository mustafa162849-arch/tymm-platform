import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { QuestionCard } from "./QuestionCard";

const q = { item_id: "i1", stem: "1/2 + 1/3 = ?", options: ["5/6", "2/5", "1/6"] };

describe("QuestionCard", () => {
  it("tıklamada indeks ve süreyi bildirir", async () => {
    const on = vi.fn();
    render(<QuestionCard q={q} onAnswer={on} locked={false} chosen={null} />);
    await userEvent.click(screen.getByRole("button", { name: /2\/5/ }));
    expect(on).toHaveBeenCalledWith(1, expect.any(Number));
  });
  it("klavye 1-3 ve A-C ile cevaplar, geçersiz tuşu yok sayar", async () => {
    const on = vi.fn();
    render(<QuestionCard q={q} onAnswer={on} locked={false} chosen={null} />);
    await userEvent.keyboard("3");
    await userEvent.keyboard("a");
    await userEvent.keyboard("9");
    expect(on.mock.calls.map((c) => c[0])).toEqual([2, 0]);
  });
  it("kilitliyken şıklar devre dışı ve tuş çalışmaz", async () => {
    const on = vi.fn();
    render(<QuestionCard q={q} onAnswer={on} locked chosen={0} verdict={false} />);
    expect(screen.getAllByRole("button").every((b) => (b as HTMLButtonElement).disabled)).toBe(true);
    await userEvent.keyboard("1");
    expect(on).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /5\/6/ }).className).toContain("wrong");
  });
  it("ödev rozetini gösterir", () => {
    render(<QuestionCard q={{ ...q, kaynak: "odev" }} onAnswer={() => {}} locked={false} chosen={null} />);
    expect(screen.getByText("Öğretmen ödevi")).toBeTruthy();
  });
});
