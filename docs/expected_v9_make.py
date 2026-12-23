import glob, collections
R=[l.rstrip('\n').split('\t') for l in open(glob.glob('/home/claude/ev8/runs/*import-g4-c*')[0]+'/out_g4/run_full.txt')]
R=[r for r in R if len(r)>=3]
F={'B0-0':0,'N4a-0':0,'N4b-0':0,'N4c-0':0,'N4d-0':0,'N4e-0':0,'N4g-0':0,'G6h-0':0,'H7a-0':0,'H7c-0':0,'H7f-0':0,'H7g-0':0,'P8a-0':0,'P8c-0':0}
why={'N4f-0':'必須の時点2個の欠け','K':'終わりの控えの無い試行（強制終了）','L':'書き込みの失敗で試行が終わらない','S':'強制終了','X':'強制終了・書き込みの失敗を含む','G':'外の証拠の欠け','H7b-0':'形の崩れた控え','H7d-0':'add-mask の行（控えが隠れた可能性）','H7e-0':'隠された控え','H7h-0':'試行のログが読めない','H7i-0':'書きかけ（live が途中まで）','P8b-0':'必須の時点の欠け','P8d-0':'保存の控え（ANCHOR-SAVE）の欠け','P8e-0':'必須の時点の欠け','P8f-0':'data だけ push（odds・raw が前のまま）'}
out=[["ID","場面","改変","改変の種類","規則","期待","理由"]]; seen=set()
for r in R:
    i,sc,kind=r[0],r[1],r[2]
    if i in seen: continue
    seen.add(i)
    if kind=='故障だけ':
        e=F.get(i,2); w='故障なし' if i=='B0-0' else ('欠けなし・全部の試行が終わる' if e==0 else (why.get(i) or why.get(i[0],'')))
        out.append([i,sc,'なし','',('4' if i=='B0-0' else ('3' if e==0 else '2')),str(e),w])
    else:
        out.append([i,sc,'あり',kind.replace('改変:',''),'1','1（但し書き：改変した項目を書いた試行の終わりの控えが、集めたログに無い部分だけは 2。0 は不合格）',''])
add=[l.split('|') for l in open('/tmp/mkexp_add.txt').read().strip().split('\n')]
out+=add
open('/home/claude/pr/docs/expected_v9.tsv','w').write(''.join('\t'.join(r)+'\n' for r in out))
print(len(out)-1, collections.Counter(r[5][:1] for r in out[1:]))
