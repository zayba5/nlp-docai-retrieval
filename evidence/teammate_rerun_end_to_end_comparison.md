** Team Mate Re-run **
Reran the end to end answer comparison for the visual model Qwen, against the BM25-line, and our proposed model LGBM-layout and ablation LGBM-text for the top-5 lines. 

Evaluated the comparison on a google colab notebook using T4 GPU, and all models were evaluated on the same 500 test questions (seed 271) that the Qwen visual model was evaluated on. 

The metrics for the top 5 lines as input match the first run of the comparison.

Qwen has the highest exact match accuracy at 83.4%, and both the LightGBM rerankers outputted better results across exact match accuracy, F1 score, and ANLS score as well, present in the answer_eval_rerun_output folder.
