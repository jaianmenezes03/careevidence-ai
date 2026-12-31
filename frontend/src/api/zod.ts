import { config, z } from "zod";

// Zod compiles its schemas with "new Function", which the security policy refuses (ADR-040).
// It reads the setting when a schema is created, so every schema takes "z" from this module.
config({ jitless: true });

export { z };
