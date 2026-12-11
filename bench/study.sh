#!/usr/bin/env bash
# Three stock aider chats through the relay (start bench/relay_up.sh first). Needs aider, git, pytest and /tmp/pg (Aider polyglot benchmark).
cd "$(dirname "$0")"; export ROOT=${ROOT:-$PWD/sess}; mkdir -p $ROOT/out $ROOT/logs
./session.sh s1 wordy bowling grep list-ops phone-number pig-latin food-chain transpose > $ROOT/logs/s1.sh.out 2>&1 &
sleep 20; ./session.sh s2 book-store connect dominoes forth go-counting grade-school hangman proverb > $ROOT/logs/s2.sh.out 2>&1 &
sleep 20; ./session.sh s3 react robot-name affine-cipher tree-building two-bucket variable-length-quantity zebra-puzzle zipper > $ROOT/logs/s3.sh.out 2>&1 &
wait; cat $ROOT/logs/s?.sh.out | grep "^=="
