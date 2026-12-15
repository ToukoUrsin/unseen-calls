#!/usr/bin/env bash
# The twelve task lists of bench/study_sentry.sh, with opencode (bench/session_opencode.sh), three chats at a time.
# Needs anthropic_relay.py on RELAY_PORT (SENTRY_ENV=sentry-opencode-haiku). Env: see session_opencode.sh.
cd "$(dirname "$0")"; export ROOT=${ROOT:-$PWD/sess_oc}; mkdir -p $ROOT/out $ROOT/logs
./session_opencode.sh s1 wordy bowling grep list-ops phone-number pig-latin food-chain transpose > $ROOT/logs/s1.sh.out 2>&1 &
sleep 20; ./session_opencode.sh s2 book-store connect dominoes forth go-counting grade-school hangman proverb > $ROOT/logs/s2.sh.out 2>&1 &
sleep 20; ./session_opencode.sh s3 react robot-name affine-cipher tree-building two-bucket variable-length-quantity zebra-puzzle zipper > $ROOT/logs/s3.sh.out 2>&1 &
wait
./session_opencode.sh s4 rest-api wordy bottle-song zebra-puzzle dominoes phone-number hangman tree-building > $ROOT/logs/s4.sh.out 2>&1 &
sleep 20; ./session_opencode.sh s5 food-chain book-store robot-name pov poker go-counting grep list-ops > $ROOT/logs/s5.sh.out 2>&1 &
sleep 20; ./session_opencode.sh s6 grade-school two-bucket affine-cipher dot-dsl sgf-parsing react bowling connect > $ROOT/logs/s6.sh.out 2>&1 &
wait
./session_opencode.sh s7 simple-linked-list beer-song transpose scale-generator paasio zipper variable-length-quantity pig-latin > $ROOT/logs/s7.sh.out 2>&1 &
sleep 20; ./session_opencode.sh s8 forth proverb dominoes grade-school react variable-length-quantity food-chain bottle-song > $ROOT/logs/s8.sh.out 2>&1 &
sleep 20; ./session_opencode.sh s9 zebra-puzzle affine-cipher book-store phone-number paasio pig-latin list-ops rest-api > $ROOT/logs/s9.sh.out 2>&1 &
wait
./session_opencode.sh s10 scale-generator hangman connect wordy simple-linked-list forth tree-building grep > $ROOT/logs/s10.sh.out 2>&1 &
sleep 20; ./session_opencode.sh s11 proverb sgf-parsing pov dot-dsl two-bucket poker bowling go-counting > $ROOT/logs/s11.sh.out 2>&1 &
sleep 20; ./session_opencode.sh s12 beer-song robot-name zipper transpose scale-generator dot-dsl rest-api go-counting > $ROOT/logs/s12.sh.out 2>&1 &
wait
cat $ROOT/logs/s*.sh.out | grep "^=="
