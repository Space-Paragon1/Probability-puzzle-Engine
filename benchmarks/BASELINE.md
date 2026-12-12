# Benchmark baseline

Produced by `python -m benchmarks.run` (best of 3) on a cloud container. Exact-solver throughput counts every state of the full space, so DP and symmetry reduction show how many assignments they account for without visiting them.

ppe 0.6.0, Python 3.13.18 on x86_64

| Group | Case | Method | States / samples | Time | Throughput | Answer |
|---|---|---|---:|---:|---:|---:|
| enumeration | 10 coins | enumeration | 1,024 | 0.9 ms | 1.2M states/s | 0.746094 |
| enumeration | 14 coins | enumeration | 16,384 | 11.2 ms | 1.5M states/s | 0.709473 |
| enumeration | 18 coins | enumeration | 262,144 | 199.2 ms | 1.3M states/s | 0.685471 |
| enumeration | 4 dice, d1 > d2 given sum | enumeration | 1,296 | 0.8 ms | 1.6M states/s | 0.406897 |
| enumeration | 6 dice, d1 > d2 given sum | enumeration | 46,656 | 29.8 ms | 1.6M states/s | 0.406674 |
| enumeration | 7 dice, d1 > d2 given sum | enumeration | 279,936 | 186.6 ms | 1.5M states/s | 0.406731 |
| symmetry | 8 dice, count of sixes | symmetry | 1,679,616 | 14.2 ms | 118.2M states/s | 0.411374 |
| symmetry | 12 dice, count of sixes | symmetry | 2,176,782,336 | 85.6 ms | 25.4G states/s | 0.623473 |
| symmetry | 16 dice, count of sixes | symmetry | 2,821,109,907,456 | 284.3 ms | 9.9T states/s | 0.774009 |
| dp | 30d6 sum | dp | 2.21 × 10^23 | 5.6 ms | 3.96 × 10^25 states/s | 0.0606683 |
| dp | 100d6 sum | dp | 6.53 × 10^77 | 54.3 ms | 1.20 × 10^79 states/s | 0.00182302 |
| dp | 300d6 sum | dp | 2.79 × 10^233 | 591.9 ms | 4.71 × 10^233 states/s | 1.94058e-07 |
| cards | poker: full house | symmetry | 371,293 | 61.2 ms | 6.1M states/s | 0.00144058 |
| cards | poker: flush | enumeration | 1,024 | 5.1 ms | 199.4k states/s | 0.00198079 |
| monte carlo | de-mere-double-six (rejection) | python | 20,000 | 304.7 ms | 65.6k samples/s | 0.493 |
| monte carlo | de-mere-double-six (rejection) | numpy | 20,000 | 28.1 ms | 710.7k samples/s | 0.4915 |
| monte carlo | de-mere-double-six (rejection) | python | 200,000 | 3,121.6 ms | 64.1k samples/s | 0.4907 |
| monte carlo | de-mere-double-six (rejection) | numpy | 200,000 | 242.1 ms | 825.9k samples/s | 0.4921 |
| monte carlo | poker-flush (rejection) | python | 20,000 | 541.0 ms | 37.0k samples/s | 0.0018 |
| monte carlo | poker-flush (rejection) | numpy | 20,000 | 16.4 ms | 1.2M samples/s | 0.00245 |
| monte carlo | poker-flush (rejection) | python | 200,000 | 5,270.1 ms | 38.0k samples/s | 0.002035 |
| monte carlo | poker-flush (rejection) | numpy | 200,000 | 154.6 ms | 1.3M samples/s | 0.002075 |
| monte carlo | disease-test (likelihood_weighting) | python | 20,000 | 103.7 ms | 192.9k samples/s | 0.02324 |
| monte carlo | disease-test (likelihood_weighting) | numpy | 20,000 | 2.4 ms | 8.5M samples/s | 0.01848 |
| monte carlo | disease-test (likelihood_weighting) | python | 200,000 | 1,018.2 ms | 196.4k samples/s | 0.0201 |
| monte carlo | disease-test (likelihood_weighting) | numpy | 200,000 | 18.7 ms | 10.7M samples/s | 0.01848 |
