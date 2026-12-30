// Is the hardware form of the requantization bit-exact with TFLite?
//
// ref_*  : the reference functions, taken over from the sources
//          google/gemmlowp fixedpoint/fixedpoint.h and
//          tensorflow/lite/kernels/internal/common.cc (double rounding, the default)
// hw_*   : what the post-processing will compute: one product, two additions,
//          one arithmetic shift per rounding
// single : the variant of ruy / TFLITE_SINGLE_ROUNDING, only counted
//
// g++ -O2 -pthread -o /tmp/check_rounding check_rounding.cpp && /tmp/check_rounding
#include <cstdint>
#include <cstdio>
#include <limits>
#include <random>
#include <thread>
#include <vector>

static int32_t ref_srdhm(int32_t a, int32_t b) {
  bool overflow = a == b && a == std::numeric_limits<int32_t>::min();
  int64_t ab_64 = int64_t(a) * int64_t(b);
  int32_t nudge = ab_64 >= 0 ? (1 << 30) : (1 - (1 << 30));
  int32_t hi = static_cast<int32_t>((ab_64 + nudge) / (1ll << 31));
  return overflow ? std::numeric_limits<int32_t>::max() : hi;
}
static int32_t ref_rdbpot(int32_t x, int exponent) {
  const int32_t mask = int32_t((1ll << exponent) - 1);
  const int32_t remainder = x & mask;
  const int32_t threshold = (mask >> 1) + (x < 0 ? 1 : 0);
  return (x >> exponent) + (remainder > threshold ? 1 : 0);
}
static int32_t ref_mbqm(int32_t x, int32_t m, int right) { return ref_rdbpot(ref_srdhm(x, m), right); }
static int32_t ref_pool(int32_t acc, int n) { return acc > 0 ? (acc + n / 2) / n : (acc - n / 2) / n; }

static int32_t hw_hi(int64_t x, int64_t m) { return int32_t((x * m + (1ll << 30)) >> 31); }
static int32_t hw_shift(int32_t hi, int e) {          // e = 0 .. 31
  int64_t half = e ? 1ll << (e - 1) : 0;
  return int32_t((int64_t(hi) + half - (hi < 0 && e)) >> e);
}
static int32_t hw_mbqm(int32_t x, int32_t m, int e) { return hw_shift(hw_hi(x, m), e); }
// shortcut input: d = q - zero point, 9 bits; the shift left by 20 is not built
static int32_t hw_add_in(int32_t d, int32_t m, int e) {
  return hw_shift(int32_t((int64_t(d) * m + (1 << 10)) >> 11), e);
}
static int32_t single(int32_t x, int32_t m, int e) {
  return int32_t((int64_t(x) * m + (1ll << (30 + e))) >> (31 + e));
}

struct Count { uint64_t n = 0, bad = 0, sgl = 0, sgl_n = 0; };

static void work(int seed, Count* c) {
  std::mt19937_64 r(seed);
  const int32_t lim[] = {0, 1, -1, 2, -2, 255, -256, 1 << 24, -(1 << 24), INT32_MAX, INT32_MIN, INT32_MAX - 1};
  const int32_t mm[] = {1 << 30, (1 << 30) + 1, INT32_MAX, INT32_MAX - 1, 0x60000000, 0};
  auto check = [&](int32_t x, int32_t m, int e) {
    c->n++;
    c->bad += ref_mbqm(x, m, e) != hw_mbqm(x, m, e);
  };
  for (int32_t x : lim) for (int32_t m : mm) for (int e = 0; e < 32; e++) check(x, m, e);
  for (int i = 0; i < 60'000'000; i++) {
    uint64_t a = r(), b = r();
    int32_t m = int32_t((1u << 30) | (a & 0x3FFFFFFF));
    int e = int(b & 31);
    int32_t x = int32_t(a >> 32) >> ((b >> 5) & 31);  // all magnitudes
    check(x, m, e);
    // values that end up near a tie of the second rounding
    if (e) {
      int32_t want = (int32_t((b >> 10) & 1023) - 512) * (1 << (e < 20 ? e : 20)) + (1 << ((e < 20 ? e : 20) - 1));
      check(int32_t(double(want) * 2147483648.0 / m) + int(b >> 60) - 8, m, e < 20 ? e : 20);
    }
    // realistic: result within the 8-bit range, shift 4..11
    int es = 4 + int((b >> 20) & 7);
    int32_t xr = int32_t(((int64_t(a >> 40) & 0xFFFFFF) - (1 << 23)) >> (15 - es));
    c->sgl_n++;
    c->sgl += single(xr, m, es) != ref_mbqm(xr, m, es);
  }
  for (int d = -255; d <= 255; d++) {                 // every shortcut input
    c->n++;
    c->bad += ref_mbqm(d * (1 << 20), 1 << 30, 0) != d * (1 << 19);   // the input with the larger scale
    for (int i = 0; i < 20000; i++) {
      int32_t m = int32_t((1u << 30) | (r() & 0x3FFFFFFF));
      int e = int(r() & 31);
      c->n++;
      c->bad += ref_mbqm(d * (1 << 20), m, e) != hw_add_in(d, m, e);
    }
  }
}

int main() {
  const int T = 12;
  std::vector<Count> c(T);
  std::vector<std::thread> th;
  for (int i = 0; i < T; i++) th.emplace_back(work, i + 1, &c[i]);
  for (auto& t : th) t.join();
  Count s;
  for (auto& x : c) { s.n += x.n; s.bad += x.bad; s.sgl += x.sgl; s.sgl_n += x.sgl_n; }
  // average pooling over 64 pixels: 2 * sum through the same multiplier with
  // m = 2^30, shift 6; every possible sum. (sum + 32) >> 6 is what the
  // testbench of the buffer does.
  int pool_bad = 0, pool_old = 0, pool_n = 0;
  for (int a = -128 * 64; a <= 127 * 64; a++, pool_n++) {
    pool_bad += ref_pool(a, 64) != hw_mbqm(2 * a, 1 << 30, 6);
    pool_old += ref_pool(a, 64) != (a + 32) >> 6;
  }
  printf("requantization and shortcut inputs: %llu cases, %llu different\n", (unsigned long long)s.n, (unsigned long long)s.bad);
  printf("average pooling: all %d sums, %d different; the testbench formula (sum + 32) >> 6: %d different\n", pool_n, pool_bad, pool_old);
  printf("single instead of double rounding, realistic range: %.3f %% of the results differ (by 1)\n", 100.0 * s.sgl / s.sgl_n);
  return s.bad || pool_bad;
}
