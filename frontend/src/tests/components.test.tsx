import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ClarifyCard } from "../components/ClarifyCard";
import { ConfidencePill } from "../components/ConfidencePill";
import { OutlookStamp } from "../components/OutlookStamp";
import { validatePlan } from "../components/PlanEditor";
import { questionOptions } from "../lib/utils";

describe("ConfidencePill", () => {
  it.each(["High", "Medium", "Low"] as const)("renders %s with text, not colour alone", (level) => {
    render(<ConfidencePill level={level} />);
    const pill = screen.getByTestId("confidence-pill");
    expect(pill).toHaveTextContent(`${level} confidence`);
    expect(pill).toHaveAttribute("data-level", level);
  });

  it("uses a different shape per level", () => {
    const { container: high } = render(<ConfidencePill level="High" />);
    const { container: med } = render(<ConfidencePill level="Medium" />);
    const { container: low } = render(<ConfidencePill level="Low" />);
    expect(high.querySelectorAll("circle")).toHaveLength(2);
    expect(med.querySelector("path")).not.toBeNull();
    expect(low.querySelectorAll("circle")).toHaveLength(1);
  });
});

describe("OutlookStamp", () => {
  it.each([
    ["Favourable", "text-favourable"],
    ["Competitive", "text-competitive"],
    ["Hard to fill", "text-hard"],
  ] as const)("%s uses its own tone and an accessible label", (label, tone) => {
    render(<OutlookStamp label={label} animate={false} />);
    const stamp = screen.getByRole("img", { name: `Hiring outlook: ${label}` });
    expect(stamp).toHaveTextContent(label);
    expect(stamp.className).toContain(tone);
  });

  it("small variant for the recent list", () => {
    render(<OutlookStamp label="Competitive" size="sm" animate={false} />);
    expect(screen.getByTestId("outlook-stamp").className).toContain("text-[10px]");
  });
});

describe("ClarifyCard", () => {
  const questions = ["Which kind of engineer: software, civil, mechanical?", "City or whole state?"];

  it("submits typed and chip answers", async () => {
    const onSubmit = vi.fn();
    render(<ClarifyCard questions={questions} round={1} onSubmit={onSubmit} />);
    expect(screen.getByText(/Question round/)).toHaveTextContent("Question round 1 of 2");
    await userEvent.click(screen.getByRole("button", { name: "software" }));
    await userEvent.type(screen.getByLabelText("City or whole state?"), "Whole state");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(onSubmit).toHaveBeenCalledWith(["software", "Whole state"]);
  });

  it("skip sends empty answers so the agent records an assumption", async () => {
    const onSubmit = vi.fn();
    render(<ClarifyCard questions={questions} round={2} onSubmit={onSubmit} />);
    await userEvent.click(screen.getByRole("button", { name: /Skip/ }));
    expect(onSubmit).toHaveBeenCalledWith(["", ""]);
  });

  it("shows a send error and lets the user retry", async () => {
    const onSubmit = vi.fn().mockRejectedValueOnce(new Error("This run is not waiting for input."));
    render(<ClarifyCard questions={questions} round={1} onSubmit={onSubmit} />);
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not waiting");
    expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled();
  });
});

describe("helpers", () => {
  it("extracts example options from questions", () => {
    expect(questionOptions("Which kind: software, civil, or other?")).toEqual(["software", "civil", "other"]);
    expect(questionOptions("City or whole state?")).toEqual([]);
  });

  it("validates plan edits like the backend schema", () => {
    const plan = {
      title_variants: [],
      where: "x",
      location_variants: [],
      country: "in",
      max_days_old: 0,
      target_postings: 5,
      include_keywords: [],
      exclude_keywords: [],
      title_only: false,
      distance_km: null,
      rationale: "",
    };
    expect(validatePlan(plan)).toHaveLength(3);
  });
});
