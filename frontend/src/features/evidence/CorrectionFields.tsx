import type { ReactNode } from "react";

import { Button } from "../../shared/ui/Button";
import { NoteField } from "./NoteField";
import { type CorrectionInput, correctionReasons, newCorrection } from "./reviewInput";

interface CorrectionFieldsProps {
  requirementIds: string[];
  corrections: CorrectionInput[];
  onChange: (corrections: CorrectionInput[]) => void;
}

/** Each correction points to one requirement of the draft and says what is wrong with it. */
export function CorrectionFields({ requirementIds, corrections, onChange }: CorrectionFieldsProps) {
  const update = (key: string, change: Partial<CorrectionInput>) => {
    onChange(corrections.map((item) => (item.key === key ? { ...item, ...change } : item)));
  };
  return (
    <>
      {corrections.map(({ key, requirementId, reason, note }, index) => (
        <fieldset key={key} className="flex min-w-0 flex-col gap-3 border-t border-line pt-3">
          <legend className="float-left font-medium">Correction {index + 1}</legend>
          <SelectField
            label="Requirement"
            // One that is not in this revision has to be chosen again.
            value={requirementIds.includes(requirementId) ? requirementId : ""}
            onChange={(value) => {
              update(key, { requirementId: value });
            }}
          >
            {requirementIds.map((id) => (
              <option key={id}>{id}</option>
            ))}
          </SelectField>
          <SelectField
            label="What is wrong"
            value={reason}
            onChange={(value) => {
              update(key, { reason: value as CorrectionInput["reason"] });
            }}
          >
            {Object.entries(correctionReasons).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </SelectField>
          <NoteField
            label="Note (optional)"
            value={note}
            onChange={(value) => {
              update(key, { note: value });
            }}
          />
          {corrections.length > 1 && (
            <Button
              className="self-start"
              onClick={() => {
                onChange(corrections.filter((item) => item.key !== key));
              }}
            >
              Remove correction {index + 1}
            </Button>
          )}
        </fieldset>
      ))}
      <Button
        className="self-start"
        onClick={() => {
          onChange([...corrections, newCorrection()]);
        }}
      >
        Add another correction
      </Button>
    </>
  );
}

interface SelectFieldProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  children: ReactNode;
}

function SelectField({ label, value, onChange, children }: SelectFieldProps) {
  return (
    <label className="flex flex-col gap-1 text-secondary">
      {label}
      <select
        required
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
        }}
        className="min-h-9 w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
      >
        <option value="">Choose one</option>
        {children}
      </select>
    </label>
  );
}
