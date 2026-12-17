#include <cstdio>
#include <cstdlib>

extern "C" unsigned hot_step(unsigned) noexcept;
extern "C" unsigned protected_step(unsigned);
extern "C" void raise_value(unsigned);

int main(int argc, char **argv) {
  if (argc != 2)
    return 1;
  const unsigned n = std::strtoul(argv[1], nullptr, 10);
  unsigned sum = 0, caught = 0;
  for (unsigned x = 0; x < n; ++x) {
    sum ^= hot_step(x);
    try {
      sum += protected_step(x);
      if ((x & 1023) == 7)
        raise_value(x);
    } catch (unsigned value) {
      sum ^= value + 9;
      ++caught;
    }
  }
  std::printf("%u %u\n", sum, caught);
}
