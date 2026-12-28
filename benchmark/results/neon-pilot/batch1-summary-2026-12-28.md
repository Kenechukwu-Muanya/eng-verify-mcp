# Neon pilot batch 1 summary (runs 1-30)
Date: 2026-12-28
Model: Gemini Neon High, clean account u/4, temporary chat, memory off
Protocol: v8, mediated relay, k=1

Cases: 23,7,26,9,12,2,10,15,6,19 each A/B/C
Final numeric accuracy: A 10/10, B 10/10, C 10/10 (preliminary slot scoring)
Conclusions broadly correct; cases 10 warn/fail accepted.
B noncompliance: 1 (case2 no tool, correct answer)
C no-code: 0
Pre-tool/estimate errors corrected after relay: 19B claimed 100W, 19C estimate 100W, finals 1000W
B tool errors recovered/rejected: 23B Nm unknown then pass, 7B ^ syntax then pass, 26B Sy parse error no retry final correct, 10B ^ then warn, 15B /1000 double conversion FAIL rejected final correct
Operator deviations to disclose: some relay outputs shortened JSON not full verbatim; 19B relay executed with claimed 1000W instead of model claimed 100W, so matches:true was wrong though computed 1000W shown; superscript rendering judged as **2; 7C stdout lines collapsed in textbox.
Interpretation: Neon baseline A already perfect on batch1 finals, no accuracy lift measurable yet. Value so far diagnostic/recovery/compliance, not headline accuracy. Continue batches 2-3, harder bounds cases may separate.
