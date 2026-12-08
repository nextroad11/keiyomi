#!/bin/sh
# git の pre-push フック：research-out 以外への push を止める（研究から本番を守る）
while read local_ref local_sha remote_ref remote_sha; do
  case "$remote_ref" in
    refs/heads/research-out|refs/heads/research) ;;
    *) echo "研究から $remote_ref へは書き込めません" >&2; exit 1 ;;
  esac
done
exit 0
