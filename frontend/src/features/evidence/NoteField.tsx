const MAX_LENGTH = 500;

interface NoteFieldProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
}

export function NoteField({ label, value, onChange, required = false }: NoteFieldProps) {
  return (
    <label className="flex flex-col gap-1 text-secondary">
      {label}
      <textarea
        rows={3}
        maxLength={MAX_LENGTH}
        required={required}
        value={value}
        onChange={({ target }) => {
          // The browser accepts spaces as an answer to a required field.
          target.setCustomValidity(required && !target.value.trim() ? "Write a reason." : "");
          onChange(target.value);
        }}
        className="w-full rounded-sm border border-control bg-surface px-3 py-2 text-text"
      />
    </label>
  );
}
