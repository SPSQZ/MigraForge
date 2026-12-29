import React from "react";
import { motion } from "framer-motion";
import { Check, Moon, Plus, Search, Sun } from "lucide-react";

/* Button ------------------------------------------------------------------ */
export function GlassButton({
  variant = "primary",
  className = "",
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "neutral";
}) {
  const variantClass =
    variant === "primary"
      ? "glass-btn-primary"
      : variant === "secondary"
        ? "glass-btn-secondary"
        : "glass-btn-neutral";
  return (
    <button className={`glass-btn ${variantClass} ${className}`} {...props}>
      <span className="relative z-10 inline-flex items-center gap-2">{children}</span>
    </button>
  );
}

/* Squircle Icon Button ---------------------------------------------------- */
export function GlassIconButton({
  className = "",
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button className={`glass-icon-btn ${className}`} {...props}>
      <span className="relative z-10 inline-flex items-center justify-center">{children}</span>
    </button>
  );
}

/* Frosted Card ------------------------------------------------------------ */
export function GlassCard({
  className = "",
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return <div className={`glass-card theme-smooth ${className}`}>{children}</div>;
}

/* Prismatic Badge / Toast Pill ------------------------------------------- */
export function GlassBadge({
  tone = "blue",
  className = "",
  children,
}: {
  tone?: "orange" | "red" | "blue" | "pass";
  className?: string;
  children: React.ReactNode;
}) {
  return <span className={`glass-badge glass-badge-${tone} ${className}`}>{children}</span>;
}

/* Fluid Glass Toggle Switch ---------------------------------------------- */
export function GlassToggle({
  checked,
  onChange,
  label,
  variant = "default",
  ariaLabel,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label?: string;
  variant?: "default" | "theme";
  ariaLabel?: string;
}) {
  return (
    <label className="inline-flex items-center gap-2.5 cursor-pointer select-none">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={ariaLabel || label || "Toggle"}
        data-on={checked ? "true" : "false"}
        data-variant={variant}
        className="fluid-toggle"
        onClick={() => onChange(!checked)}
      >
        <motion.span
          className="fluid-toggle-thumb"
          animate={{ x: checked ? 26 : 0 }}
          transition={{ type: "spring", stiffness: 520, damping: 32 }}
        >
          {variant === "theme" ? (
            checked ? (
              <Moon size={12} className="text-blue-700" />
            ) : (
              <Sun size={12} className="text-orange-500" />
            )
          ) : null}
        </motion.span>
      </button>
      {label ? <span className="text-sm font-medium text-[var(--ink-muted)]">{label}</span> : null}
    </label>
  );
}

/* Search / Command Bar with "+" Action Segment --------------------------- */
export function GlassCommandBar({
  value,
  onChange,
  onSubmit,
  placeholder,
  loading = false,
  suggestions = [],
  actionLabel = "Analyze",
}: {
  value: string;
  onChange: (val: string) => void;
  onSubmit: () => void;
  placeholder: string;
  loading?: boolean;
  suggestions?: Array<{ label: string; value: string }>;
  actionLabel?: string;
}) {
  return (
    <div className="space-y-3">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit();
        }}
        className="glass-capsule flex items-center pl-4 pr-1.5 py-1.5 gap-2"
      >
        <Search size={18} className="text-[var(--ink-muted)] shrink-0" />
        <input
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="flex-1 bg-transparent outline-none text-[0.95rem] font-medium text-[var(--ink)] placeholder:text-[var(--ink-soft)] py-2 min-w-0"
        />
        <button
          type="submit"
          disabled={loading || !value.trim()}
          title={actionLabel}
          className="glass-btn glass-btn-primary !px-4 !py-2 shrink-0"
        >
          <span className="relative z-10 inline-flex items-center gap-1.5">
            <Plus size={16} />
            <span className="hidden sm:inline">{loading ? "Working..." : actionLabel}</span>
          </span>
        </button>
      </form>
      {suggestions.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 px-1">
          <span className="text-xs font-medium text-[var(--ink-soft)]">Suggestions:</span>
          {suggestions.map((s) => (
            <button
              key={s.label}
              type="button"
              onClick={() => onChange(s.value)}
              className="glass-badge glass-badge-blue cursor-pointer hover:brightness-105 transition"
            >
              {s.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/* Select + Check Capsule Row --------------------------------------------- */
export function GlassSelectRow({
  selected,
  onClick,
  title,
  subtitle,
  meta,
}: {
  selected: boolean;
  onClick: () => void;
  title: string;
  subtitle?: string;
  meta?: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`glass-capsule w-full flex items-center justify-between gap-3 px-4 py-2.5 text-left transition-all ${
        selected
          ? "!border-orange-400/70 ring-1 ring-orange-400/35"
          : "hover:translate-x-0.5"
      }`}
    >
      <div className="min-w-0 flex-1">
        <div className="text-sm font-semibold text-[var(--ink)] truncate">{title}</div>
        {subtitle ? (
          <div className="text-xs text-[var(--ink-soft)] truncate">{subtitle}</div>
        ) : null}
      </div>
      <div className="flex items-center gap-2.5 shrink-0">
        {meta}
        <span
          className={`w-6 h-6 rounded-lg flex items-center justify-center border transition-all ${
            selected
              ? "bg-gradient-to-br from-teal-400 to-emerald-600 border-white/60 text-white shadow-[0_4px_12px_rgba(16,185,129,0.45)]"
              : "bg-white/30 dark:bg-white/5 border-[var(--glass-edge-outer)] text-transparent"
          }`}
        >
          <Check size={14} strokeWidth={3} />
        </span>
      </div>
    </button>
  );
}

/* Sliding Fluid Tabs ----------------------------------------------------- */
export function GlassTabs<T extends string>({
  tabs,
  active,
  onChange,
  layoutId = "active-glass-tab",
}: {
  tabs: Array<{ id: T; label: string; icon?: React.ReactNode }>;
  active: T;
  onChange: (id: T) => void;
  layoutId?: string;
}) {
  return (
    <div className="glass-capsule inline-flex items-center gap-1 p-1.5 max-w-full overflow-x-auto">
      {tabs.map((tab) => {
        const isActive = tab.id === active;
        return (
          <button
            key={tab.id}
            type="button"
            onClick={() => onChange(tab.id)}
            className={`relative px-3.5 py-1.5 rounded-full text-xs sm:text-sm font-semibold whitespace-nowrap transition-colors ${
              isActive ? "text-white" : "text-[var(--ink-muted)] hover:text-[var(--ink)]"
            }`}
          >
            {isActive ? (
              <motion.span
                layoutId={layoutId}
                transition={{ type: "spring", stiffness: 460, damping: 34 }}
                className="absolute inset-0 rounded-full"
                style={{
                  background: "linear-gradient(115deg, #e63946 0%, #ff6b2b 58%, #ff9f1c 100%)",
                  boxShadow:
                    "0 8px 18px -6px rgba(255,107,43,0.6), inset 0 2px 3px rgba(255,255,255,0.55)",
                }}
              />
            ) : null}
            <span className="relative z-10 inline-flex items-center gap-1.5">
              {tab.icon}
              {tab.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}
