import React from "react";

interface SwitchToggleProps {
  label: string;
  hint?: string;
  checked: boolean;
  disabled?: boolean;
  dangerWhenOn?: boolean;
  compact?: boolean;
  onChange: (next: boolean) => void;
}

export const SwitchToggle: React.FC<SwitchToggleProps> = ({
  label,
  hint,
  checked,
  disabled = false,
  dangerWhenOn = false,
  compact = false,
  onChange,
}) => {
  const handleToggle = () => {
    if (!disabled) onChange(!checked);
  };

  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      title={hint || label}
      onClick={handleToggle}
      className={`switch-row ${compact ? "switch-row--compact" : ""} ${
        disabled ? "disabled" : ""
      } ${dangerWhenOn && checked ? "danger-on" : ""}`}
    >
      <span className="switch-text" style={{ textAlign: "left" }}>
        <span className="switch-label">{label}</span>
        {hint && !compact && <span className="switch-hint">{hint}</span>}
      </span>
      <span className={`switch-track ${checked ? "checked" : ""}`} aria-hidden="true">
        <span className="switch-thumb" />
      </span>
    </button>
  );
};
