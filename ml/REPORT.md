# GANShield IDS model report

How the deployed model was chosen and how well it does, measured on real,
held-out CSE-CIC-IDS2018 traffic and on live captured traffic. Reproduce with
`python ml/augment_benchmark.py --gan-dir <path to ganshield_gan_wip> --benign-train 1100000 --drop-labels Infiltration`
(add `--final tablegan_e300` to train the deployed model).

## The deployed setup

| | Primary model | Specialist model |
|---|---|---|
| File | `Backend/model/xgb_IDS_model.json` | `Backend/model/specialist/xgb_IDS_model.json` |
| Trained on | GANShield GAN project data: streaming subset (9 attack classes), Friday-23-02 and Thursday-22-02 (Benign + web attacks), + TableGAN rows for the 5 scarce classes | The original model, all of CSE-CIC-IDS2018 (training code not available) |
| Classes | 10: Benign, Bot, Brute Force Web, Brute Force XSS, DDoS, DoS GoldenEye, DoS Hulk, DoS SlowHTTPTest, DoS Slowloris, SQL Injection | Used only for **FTP-BruteForce** and **SSH-Bruteforce** |
| Role | Decides every verdict | Replaces the verdict when it names FTP/SSH brute force with confidence >= 0.9 |

Served labels: 12 (the primary's 10 + FTP-BruteForce + SSH-Bruteforce). The
three DDoS tools (LOIC-HTTP, LOIC-UDP, HOIC) are one "DDoS" class: the GAN
project's data merges them. **Infiltration is left out** (see finding 2).

**Final training set** (2.34M rows): 202k real attack flows, 362 extra
Thursday web attacks, 2.1M Benign flows from both days, and 41.5k TableGAN
rows (Brute Force Web +7240, Brute Force XSS +3020, DoS SlowHTTPTest +14454,
DoS Slowloris +15750, SQL Injection +1060). XGBoost, 300 trees, depth 8.
Benign and other non-subset rows are clipped to the subset's per-column range
because the subset was winsorised by the GAN project's preprocessing; for
trees this is equivalent to serving raw values.

## Key findings

1. **Benign volume matters most.** With 50k Benign rows (as many as the
   Infiltration class), 16% of a new day's Benign traffic was flagged. With
   all of Friday's 1.05M Benign rows that fell to 0.20%.
2. **Infiltration is label noise.** CSE-CIC-IDS2018's Infiltration flows are
   mostly ordinary traffic from the infected host. Even with 1M Benign rows,
   a live loopback capture of normal requests had **14 of 80 flows flagged as
   Infiltration**. Without the class, the same day's false alarms fell to
   **0.00%** (0 of 100k) and a fresh live capture classified **all 187 normal
   flows as Benign** (mean confidence 0.983). Cost: web-attack F1 0.862 → 0.845.
3. **GAN augmentation helps modestly.** Without Infiltration, TableGAN raised
   web-attack F1 from 0.840 (real only) to 0.845, CTGAN-300 to 0.852 and
   random oversampling to 0.855. The GAN arms let 4-5% of web attacks through
   as Benign (TableGAN 96.0% detection vs 99.5% real-only and 99.6%
   oversampling). TableGAN (300 epochs) was chosen for the project: zero
   false alarms and the lowest variance across seeds.
4. **Better than the original model on unseen web attacks.** On the same
   Thursday test the original model scored web-attack F1 0.756 with 72.9%
   detection (and it was very likely trained on that day). Its rebuilt
   15-class encoder named those classes correctly, confirming the label fix.
5. **The specialist rarely interferes.** Across 2.35M non-SSH/FTP flows it
   overrode 229 verdicts (0.01%): 0 of 2.1M Benign, and 228 DoS SlowHTTPTest
   flows renamed FTP-BruteForce (still attacks; the two are near-identical on
   port 21 in CSE-CIC-IDS2018).

## Limits

- Only Brute Force Web / XSS / SQL Injection have a truly unseen test day;
  the other classes come only from the streaming subset (in-distribution).
- The existing GAN CSVs were fit on every real row, so GAN arms are scored
  only on the cross-day test. The GAN project's own `outputs/split` report
  (GAN re-fit per fold) found +0.023 macro-F1 for XGBoost.
- FTP/SSH detection relies on the original model; there is no held-out
  FTP/SSH data here to measure it. Infiltration is not detected at all.
- The live check used loopback traffic on one machine; other networks can
  still differ (the Suspicious flag softens this).

## Round 2 (deployed): cross-day without Infiltration

Train Fri-23-02 + subset, test Thu-22-02 (100k Benign + 249/79/34 web
attacks); same XGBoost; mean ± std over 3 seeds.

| arm | macro F1 | focus F1 | focus recall | attack detection | benign FPR |
|---|---|---|---|---|---|
| real | 0.8797 ± 0.0040 | 0.8396 ± 0.0053 | 0.8430 ± 0.0020 | 0.9945 ± 0.0000 | 0.0001 ± 0.0000 |
| tablegan_e300 | 0.8839 ± 0.0009 | 0.8452 ± 0.0011 | 0.8429 ± 0.0020 | 0.9604 ± 0.0042 | 0.0000 ± 0.0000 |
| ctgan_e150 | 0.8857 ± 0.0035 | 0.8477 ± 0.0047 | 0.8355 ± 0.0066 | 0.9494 ± 0.0042 | 0.0000 ± 0.0000 |
| ctgan_e300 | 0.8887 ± 0.0057 | 0.8516 ± 0.0076 | 0.8207 ± 0.0057 | 0.9494 ± 0.0016 | 0.0001 ± 0.0000 |
| ros | 0.8910 ± 0.0017 | 0.8547 ± 0.0022 | 0.8776 ± 0.0049 | 0.9963 ± 0.0042 | 0.0002 ± 0.0000 |
| smote | 0.8823 ± 0.0122 | 0.8431 ± 0.0162 | 0.8906 ± 0.0089 | 1.0000 ± 0.0000 | 0.0005 ± 0.0000 |

Per-class F1 (mean over seeds):

| arm | Benign | Brute Force Web | Brute Force XSS | SQL Injection |
|---|---|---|---|---|
| real | 1.000 | 0.946 | 0.915 | 0.657 |
| tablegan_e300 | 1.000 | 0.922 | 0.927 | 0.687 |
| ctgan_e150 | 1.000 | 0.935 | 0.899 | 0.709 |
| ctgan_e300 | 1.000 | 0.942 | 0.900 | 0.713 |
| ros | 1.000 | 0.921 | 0.932 | 0.711 |
| smote | 1.000 | 0.872 | 0.938 | 0.719 |

## Round 1: with Infiltration (superseded)

Generated 2026-12-05 12:57 UTC by `ml/augment_benchmark.py`.
Same XGBoost (300 trees, depth 8) in every arm; mean ± std over seeds.
Synthetic rows added per class (every non-real arm): {'Brute Force Web': 7240, 'Brute Force XSS': 3020, 'DoS SlowHTTPTest': 14454, 'DoS Slowloris': 15750, 'SQL Injection': 1060}.

### Cross-day (train Fri-23-02 + subset, test Thu-22-02; GANs never saw this day)

| arm | macro F1 | focus F1 | focus recall | attack detection | benign FPR |
|---|---|---|---|---|---|
| ctgan_e150 | 0.8985 ± 0.0047 | 0.8651 ± 0.0063 | 0.8197 ± 0.0079 | 0.9705 ± 0.0016 | 0.0020 ± 0.0001 |
| ctgan_e300 | 0.8883 ± 0.0063 | 0.8514 ± 0.0084 | 0.8065 ± 0.0096 | 0.9512 ± 0.0042 | 0.0020 ± 0.0001 |
| real | 0.8877 ± 0.0030 | 0.8507 ± 0.0040 | 0.8282 ± 0.0090 | 0.9936 ± 0.0016 | 0.0020 ± 0.0001 |
| ros | 0.8869 ± 0.0020 | 0.8495 ± 0.0026 | 0.8502 ± 0.0022 | 1.0000 ± 0.0000 | 0.0022 ± 0.0001 |
| smote | 0.8846 ± 0.0053 | 0.8465 ± 0.0070 | 0.8680 ± 0.0122 | 1.0000 ± 0.0000 | 0.0024 ± 0.0001 |
| tablegan_e300 | 0.8964 ± 0.0017 | 0.8622 ± 0.0023 | 0.8271 ± 0.0000 | 1.0000 ± 0.0000 | 0.0020 ± 0.0000 |

Per-class F1 (mean over seeds):

| arm | Benign | Brute Force Web | Brute Force XSS | SQL Injection |
|---|---|---|---|---|
| ctgan_e150 | 0.999 | 0.947 | 0.887 | 0.761 |
| ctgan_e300 | 0.999 | 0.936 | 0.894 | 0.724 |
| real | 0.999 | 0.940 | 0.917 | 0.695 |
| ros | 0.999 | 0.912 | 0.929 | 0.708 |
| smote | 0.999 | 0.880 | 0.948 | 0.712 |
| tablegan_e300 | 0.999 | 0.949 | 0.943 | 0.694 |

### In-distribution 70/30 split (all classes; GAN CSV arms excluded: leakage)

| arm | macro F1 | focus F1 | focus recall | attack detection | benign FPR |
|---|---|---|---|---|---|
| real | 0.9198 ± 0.0094 | 0.8869 ± 0.0209 | 0.8422 ± 0.0264 | 0.9097 ± 0.0004 | 0.0013 ± 0.0001 |
| ros | 0.9188 ± 0.0147 | 0.8847 ± 0.0325 | 0.8869 ± 0.0422 | 0.9097 ± 0.0006 | 0.0014 ± 0.0001 |
| smote | 0.9000 ± 0.0105 | 0.8435 ± 0.0237 | 0.9057 ± 0.0340 | 0.9098 ± 0.0008 | 0.0017 ± 0.0001 |

Per-class F1 (mean over seeds):

| arm | Benign | Bot | Brute Force Web | Brute Force XSS | DDoS | DoS GoldenEye | DoS Hulk | DoS SlowHTTPTest | DoS Slowloris | Infiltration | SQL Injection |
|---|---|---|---|---|---|---|---|---|---|---|---|
| real | 0.989 | 1.000 | 0.729 | 0.935 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.695 | 0.771 |
| ros | 0.989 | 1.000 | 0.707 | 0.955 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.695 | 0.762 |
| smote | 0.988 | 1.000 | 0.553 | 0.959 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.694 | 0.706 |
