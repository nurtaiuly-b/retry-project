# Results summary (mean over repeats)

## Scenario `burst`

| delay ms | policy | success | success in bad period | goodput req/s | p95/p99 ms | amplification | recovery s | failed | timed out | runs |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | exp. backoff + jitter | 0.349 | 0.337 | 28.9 | 1059 / 1456 | 4.50 | 14.0 | 594 | 1020 | 2 |
| 0 | static budget | 0.860 | 0.704 | 71.1 | 496 / 573 | 1.10 | 0.0 | 348 | 0 | 2 |
| 0 | adaptive, signal only | 0.862 | 0.708 | 71.3 | 531 / 668 | 1.09 | 0.0 | 342 | 0 | 2 |
| 0 | signal only + staleness (ours) | 0.859 | 0.702 | 71.0 | 526 / 663 | 1.09 | 0.5 | 350 | 0 | 2 |
| 0 | signal only + staleness v2 (our fix) | 0.860 | 0.705 | 71.1 | 542 / 695 | 1.09 | 0.0 | 347 | 0 | 2 |
| 0 | RetryGuard | 0.856 | 0.696 | 70.8 | 797 / 1251 | 1.27 | 0.0 | 354 | 4 | 2 |
| 0 | RetryGuard + budget | 0.857 | 0.697 | 70.8 | 486 / 530 | 1.03 | 0.0 | 356 | 0 | 2 |
| 3000 | exp. backoff + jitter | 0.342 | 0.324 | 28.3 | 982 / 1394 | 4.20 | 14.0 | 658 | 972 | 2 |
| 3000 | static budget | 0.859 | 0.702 | 71.0 | 501 / 574 | 1.10 | 0.0 | 351 | 0 | 2 |
| 3000 | adaptive, signal only | 0.858 | 0.700 | 71.0 | 551 / 685 | 1.13 | 0.0 | 352 | 0 | 2 |
| 3000 | signal only + staleness (ours) | 0.857 | 0.697 | 70.8 | 482 / 493 | 1.00 | 0.0 | 356 | 0 | 2 |
| 3000 | signal only + staleness v2 (our fix) | 0.857 | 0.700 | 70.9 | 542 / 671 | 1.13 | 0.5 | 354 | 0 | 2 |
| 3000 | RetryGuard | 0.849 | 0.682 | 70.2 | 887 / 1326 | 1.27 | 0.0 | 371 | 4 | 2 |
| 3000 | RetryGuard + budget | 0.857 | 0.699 | 70.8 | 483 / 523 | 1.03 | 0.0 | 355 | 0 | 2 |

## Scenario `degrade`

| delay ms | policy | success | success in bad period | goodput req/s | p95/p99 ms | amplification | recovery s | failed | timed out | runs |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | exp. backoff + jitter | 0.496 | 0.687 | 29.2 | 960 / 1525 | 4.82 | 12.0 | 126 | 760 | 2 |
| 0 | static budget | 0.967 | 0.901 | 56.8 | 903 / 960 | 1.04 | 0.0 | 58 | 0 | 2 |
| 0 | adaptive, signal only | 0.968 | 0.902 | 56.9 | 897 / 968 | 1.03 | 0.0 | 56 | 0 | 2 |
| 0 | signal only + staleness (ours) | 0.969 | 0.906 | 56.9 | 901 / 954 | 1.03 | 0.0 | 54 | 0 | 2 |
| 0 | signal only + staleness v2 (our fix) | 0.970 | 0.907 | 57.0 | 900 / 965 | 1.03 | 0.0 | 54 | 0 | 2 |
| 0 | RetryGuard | 0.947 | 0.838 | 55.6 | 903 / 1208 | 1.29 | 0.0 | 87 | 8 | 2 |
| 0 | RetryGuard + budget | 0.966 | 0.897 | 56.8 | 902 / 957 | 1.02 | 0.0 | 60 | 0 | 2 |
| 3000 | exp. backoff + jitter | 0.523 | 0.723 | 30.7 | 1081 / 1487 | 4.93 | 12.0 | 110 | 732 | 2 |
| 3000 | static budget | 0.967 | 0.899 | 56.8 | 913 / 970 | 1.04 | 0.0 | 59 | 0 | 2 |
| 3000 | adaptive, signal only | 0.968 | 0.901 | 56.8 | 901 / 956 | 1.04 | 0.0 | 58 | 0 | 2 |
| 3000 | signal only + staleness (ours) | 0.966 | 0.898 | 56.8 | 886 / 919 | 1.00 | 0.0 | 60 | 0 | 2 |
| 3000 | signal only + staleness v2 (our fix) | 0.968 | 0.901 | 56.8 | 902 / 964 | 1.04 | 0.0 | 57 | 0 | 2 |
| 3000 | RetryGuard | 0.943 | 0.828 | 55.4 | 884 / 1238 | 1.28 | 0.0 | 92 | 9 | 2 |
| 3000 | RetryGuard + budget | 0.968 | 0.902 | 56.9 | 903 / 964 | 1.03 | 0.0 | 57 | 0 | 2 |

## Scenario `transient`

| delay ms | policy | success | success in bad period | goodput req/s | p95/p99 ms | amplification | recovery s | failed | timed out | runs |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | exp. backoff + jitter | 1.000 | 1.000 | 58.8 | 151 / 295 | 1.08 | 0.0 | 0 | 0 | 2 |
| 0 | static budget | 0.980 | 0.896 | 57.6 | 121 / 188 | 1.05 | 0.0 | 34 | 0 | 2 |
| 0 | adaptive, signal only | 0.996 | 0.978 | 58.5 | 149 / 276 | 1.08 | 0.0 | 8 | 0 | 2 |
| 0 | signal only + staleness (ours) | 0.999 | 0.994 | 58.7 | 152 / 283 | 1.08 | 0.0 | 2 | 0 | 2 |
| 0 | signal only + staleness v2 (our fix) | 0.995 | 0.971 | 58.4 | 152 / 275 | 1.08 | 0.0 | 10 | 0 | 2 |
| 0 | RetryGuard | 1.000 | 1.000 | 58.8 | 156 / 321 | 1.08 | 0.0 | 0 | 0 | 2 |
| 0 | RetryGuard + budget | 0.969 | 0.833 | 56.9 | 120 / 183 | 1.04 | 0.0 | 55 | 0 | 2 |
| 3000 | exp. backoff + jitter | 1.000 | 1.000 | 58.8 | 151 / 266 | 1.08 | 0.0 | 0 | 0 | 2 |
| 3000 | static budget | 0.978 | 0.882 | 57.5 | 121 / 189 | 1.05 | 0.0 | 39 | 0 | 2 |
| 3000 | adaptive, signal only | 0.999 | 0.992 | 58.7 | 146 / 269 | 1.07 | 0.0 | 2 | 0 | 2 |
| 3000 | signal only + staleness (ours) | 0.946 | 0.718 | 55.6 | 96 / 135 | 1.00 | 0.0 | 94 | 0 | 2 |
| 3000 | signal only + staleness v2 (our fix) | 0.998 | 0.990 | 58.6 | 150 / 247 | 1.08 | 0.0 | 4 | 0 | 2 |
| 3000 | RetryGuard | 1.000 | 1.000 | 58.8 | 148 / 287 | 1.08 | 0.0 | 0 | 0 | 2 |
| 3000 | RetryGuard + budget | 0.974 | 0.864 | 57.2 | 121 / 196 | 1.05 | 0.0 | 45 | 0 | 2 |
