import { act, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useAsync, percent } from "./ui";

function Probe({ fn, dep }: { fn: () => Promise<string>; dep: number }) {
  const { data, loading } = useAsync(fn, [dep]);
  return <p>{loading ? "yukleniyor" : data}</p>;
}

describe("useAsync", () => {
  it("geç gelen eski yanıt yenisinin üstüne yazılmaz", async () => {
    let slow!: (v: string) => void;
    const first = () => new Promise<string>((r) => { slow = r; });
    const { rerender } = render(<Probe fn={first} dep={1} />);
    rerender(<Probe fn={() => Promise.resolve("yeni")} dep={2} />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByText("yeni")).toBeTruthy();
    await act(async () => { slow("eski"); await Promise.resolve(); });
    expect(screen.getByText("yeni")).toBeTruthy();
  });
  it("percent null'u çizgiyle gösterir", () => {
    expect(percent(null)).toBe("–");
    expect(percent(0.756)).toBe("%76");
  });
});
