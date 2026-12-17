import { describe, expect, it } from "vitest";
import {
  defaultPlanDate,
  formatDate,
  formatIst,
  formatWindow,
  toIstParts,
} from "../utils/format";

describe("IST formatting helpers", () => {
  it("converts UTC instants to fixed +05:30 IST date and time parts", () => {
    expect(toIstParts("2026-01-01T00:30:00Z")).toEqual({
      date: "2026-01-01",
      time: "06:00",
    });
    expect(toIstParts("2026-01-01T18:30:00Z")).toEqual({
      date: "2026-01-02",
      time: "00:00",
    });
  });

  it("formats displayed timestamps in IST with an explicit timezone label", () => {
    expect(formatDate("2026-01-01T00:30:00Z")).toBe("01 Jan 2026, 06:00 IST");
    expect(formatIst("2026-01-01T20:15:00Z")).toBe("02 Jan 2026, 01:45 IST");
    expect(formatDate(null)).toBe("—");
  });

  it("formats same-day and cross-midnight windows in readable IST", () => {
    expect(
      formatWindow("2026-01-01T00:30:00Z", "2026-01-01T02:30:00Z")
    ).toBe("01 Jan 2026, 06:00 IST to 08:00 IST (same day)");
    expect(
      formatWindow("2026-01-01T18:00:00Z", "2026-01-01T20:00:00Z")
    ).toBe("01 Jan 2026, 23:30 IST to 02 Jan 2026, 01:30 IST");
  });

  it("derives the default planning date as tomorrow in IST, not the browser timezone", () => {
    // 2026-01-01T20:00Z is already 02 Jan 01:30 IST, so IST tomorrow is 03 Jan.
    expect(defaultPlanDate(Date.parse("2026-01-01T20:00:00Z"))).toBe("2026-01-03");
    // 2026-01-01T18:00Z is 01 Jan 23:30 IST, so IST tomorrow is 02 Jan.
    expect(defaultPlanDate(Date.parse("2026-01-01T18:00:00Z"))).toBe("2026-01-02");
  });
});
