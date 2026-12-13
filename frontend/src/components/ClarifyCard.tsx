import { motion } from "framer-motion";
import { MessageCircleQuestion } from "lucide-react";
import { useState, type FormEvent } from "react";
import { questionOptions } from "../lib/utils";
import { Button, Chip, inputClass } from "./ui";

interface Props {
  questions: string[];
  round: number;
  maxRounds?: number;
  onSubmit: (answers: string[]) => Promise<void> | void;
}

/** The clarification pause: one field per question, option chips + free text. */
export function ClarifyCard({ questions, round, maxRounds = 2, onSubmit }: Props) {
  const [answers, setAnswers] = useState<string[]>(() => questions.map(() => ""));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = (i: number, v: string) => setAnswers((a) => a.map((x, j) => (j === i ? v : x)));

  async function send(values: string[]) {
    setBusy(true);
    setError(null);
    try {
      await onSubmit(values);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send your answer.");
      setBusy(false);
    }
  }

  return (
    <motion.section
      role="region"
      aria-labelledby="clarify-title"
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.22, ease: "easeOut" }}
      className="card border-competitive/60 p-5"
      data-testid="clarify-card"
    >
      <div className="mb-4 flex items-start gap-3">
        <MessageCircleQuestion className="mt-0.5 shrink-0 text-competitive" size={20} aria-hidden />
        <div>
          <h2 id="clarify-title" className="font-display text-xl text-ink">
            The scout needs a quick answer
          </h2>
          <p className="text-sm text-muted">
            Question round <span className="num">{round}</span> of <span className="num">{maxRounds}</span>.
            Short answers are fine.
          </p>
        </div>
      </div>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void send(answers.map((a) => a.trim()));
        }}
        className="space-y-5"
      >
        {questions.map((q, i) => {
          const opts = questionOptions(q);
          const id = `answer-${round}-${i}`;
          return (
            <fieldset key={q} className="space-y-2">
              <legend className="mb-1 text-sm font-medium text-ink">
                <label htmlFor={id}>{q}</label>
              </legend>
              {opts.length > 0 && (
                <div className="flex flex-wrap gap-2" role="group" aria-label="Suggested answers">
                  {opts.map((o) => (
                    <Chip key={o} selected={answers[i] === o} onClick={() => set(i, o)}>
                      {o}
                    </Chip>
                  ))}
                </div>
              )}
              <input
                id={id}
                className={inputClass}
                value={answers[i]}
                placeholder="Type an answer…"
                onChange={(e) => set(i, e.target.value)}
                autoFocus={i === 0}
              />
            </fieldset>
          );
        })}
        {error && (
          <p role="alert" className="text-sm text-hard">
            {error}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" variant="primary" disabled={busy}>
            Continue
          </Button>
          <Button
            type="button"
            variant="ghost"
            disabled={busy}
            onClick={() => void send(questions.map(() => ""))}
          >
            Skip — use your best guess
          </Button>
        </div>
      </form>
    </motion.section>
  );
}
