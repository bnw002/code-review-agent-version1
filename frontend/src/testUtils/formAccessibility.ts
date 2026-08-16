/** Regression guard against a class of bug found in the running UI
 * (2026-08-10): `RepositorySelector`'s branch <select> had neither a
 * placeholder <option> nor a visible on-screen label — only an
 * `aria-label`. Combined with a repository that genuinely has zero
 * branches (every repository in the local dev database at the time),
 * the control rendered with no options at all: visually indistinguishable
 * from the field not existing on the page.
 *
 * These two checks encode the conditions that must always hold for any
 * <select> in this app, so the same defect can be caught by a test
 * instead of only by someone clicking through the real UI against real
 * data. Deliberately framework-agnostic (no vitest/RTL import) so it
 * stays outside `tsconfig.app.json`'s test-type isolation concerns (see
 * the UI Development Process Report, Iteration 2) — call it from a test
 * with plain `expect(getSelectAccessibilityIssues(el)).toEqual([])`. */
export function getSelectAccessibilityIssues(select: HTMLSelectElement): string[] {
  const name = select.getAttribute("aria-label") || select.name || "(unnamed select)";
  const issues: string[] = [];

  if (select.options.length === 0) {
    issues.push(
      `<select> "${name}" has zero <option> elements — an empty select renders as a ` +
        "near-invisible control indistinguishable from being absent. Add a placeholder option.",
    );
  }

  const visibleLabel =
    select.closest("label") ??
    (select.id ? document.querySelector(`label[for="${select.id}"]`) : null);
  if (!visibleLabel || !visibleLabel.textContent?.trim()) {
    issues.push(
      `<select> "${name}" has no visible on-screen <label> text — an aria-label alone ` +
        "is invisible to sighted users.",
    );
  }

  return issues;
}