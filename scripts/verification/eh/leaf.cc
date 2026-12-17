// Compiled separately so the caller cannot infer whether protected_step throws.
extern "C" unsigned hot_step(unsigned x) noexcept { return x * 5 + 7; }
extern "C" unsigned protected_step(unsigned x) { return x * 3 + 1; }

extern "C" void raise_value(unsigned x) { throw x; }
