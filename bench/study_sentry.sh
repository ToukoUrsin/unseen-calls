#!/usr/bin/env bash
# Twelve stock aider chats (three at a time), traced in process by sentry_aider.py (Sentry's LiteLLM integration + aider spans).
# Env: see session_sentry.sh. With /clear between tasks: CLEAR=1 SENTRY_ENV=sentry-aider-haiku-clear ROOT=... ./bench/study_sentry.sh. The same chats with the counting fix: COUNT=--count-every-call SENTRY_ENV=sentry-aider-haiku-fix ROOT=... ./bench/study_sentry.sh
cd "$(dirname "$0")"; export ROOT=${ROOT:-$PWD/sess_sentry}; mkdir -p $ROOT/out $ROOT/logs
./session_sentry.sh s1 wordy bowling grep list-ops phone-number pig-latin food-chain transpose > $ROOT/logs/s1.sh.out 2>&1 &
sleep 20; ./session_sentry.sh s2 book-store connect dominoes forth go-counting grade-school hangman proverb > $ROOT/logs/s2.sh.out 2>&1 &
sleep 20; ./session_sentry.sh s3 react robot-name affine-cipher tree-building two-bucket variable-length-quantity zebra-puzzle zipper > $ROOT/logs/s3.sh.out 2>&1 &
wait
./session_sentry.sh s4 rest-api wordy bottle-song zebra-puzzle dominoes phone-number hangman tree-building > $ROOT/logs/s4.sh.out 2>&1 &
sleep 20; ./session_sentry.sh s5 food-chain book-store robot-name pov poker go-counting grep list-ops > $ROOT/logs/s5.sh.out 2>&1 &
sleep 20; ./session_sentry.sh s6 grade-school two-bucket affine-cipher dot-dsl sgf-parsing react bowling connect > $ROOT/logs/s6.sh.out 2>&1 &
wait
./session_sentry.sh s7 simple-linked-list beer-song transpose scale-generator paasio zipper variable-length-quantity pig-latin > $ROOT/logs/s7.sh.out 2>&1 &
sleep 20; ./session_sentry.sh s8 forth proverb dominoes grade-school react variable-length-quantity food-chain bottle-song > $ROOT/logs/s8.sh.out 2>&1 &
sleep 20; ./session_sentry.sh s9 zebra-puzzle affine-cipher book-store phone-number paasio pig-latin list-ops rest-api > $ROOT/logs/s9.sh.out 2>&1 &
wait
./session_sentry.sh s10 scale-generator hangman connect wordy simple-linked-list forth tree-building grep > $ROOT/logs/s10.sh.out 2>&1 &
sleep 20; ./session_sentry.sh s11 proverb sgf-parsing pov dot-dsl two-bucket poker bowling go-counting > $ROOT/logs/s11.sh.out 2>&1 &
sleep 20; ./session_sentry.sh s12 beer-song robot-name zipper transpose scale-generator dot-dsl rest-api go-counting > $ROOT/logs/s12.sh.out 2>&1 &
wait; cat $ROOT/logs/s*.sh.out | grep "^=="
