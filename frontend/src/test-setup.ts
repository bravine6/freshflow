// Referenced by vite.config.ts's test.setupFiles. Registers the jest-dom matchers
// (toBeInTheDocument, etc.) against Vitest's own `expect`, both at runtime and in
// TypeScript's types, via the dedicated vitest subpath (not the bare package, which
// augments Jest's types instead).
import '@testing-library/jest-dom/vitest'
