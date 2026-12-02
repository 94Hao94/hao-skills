#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: publish_lark.sh --file <path> --space-id <id> --index-node <node_token> [options]

Archive a finalized deliverable (.docx / .pptx / other file) into a Feishu Wiki index node.

Required:
  --file <path>              Local deliverable file path
  --space-id <id>            Target Feishu wiki space_id
  --index-node <node_token>  Target index node_token (e.g. 一、内部文档 or 二、正式文档)

Options:
  --name <title>             Online node title (default: local file stem)
  --doc-type <type>          docx | slides | file (default: auto-detected from extension)
  --version <ver>            Version label for index row (default: V1.0)
  --date <YYYY-MM>           Date label for index row (default: current YYYY-MM)
  --ref-no <no>              Contract/reference number for index row (default: —)
  --summary <text>           One-line description for index row (default: "")
  --attachment-note <text>   Note placed under # 附件 -> ## 附件一　Word 版原件
  --skip-verify              Skip docs +media-download MD5 round-trip verification
  --dry-run                  Print exact lark-cli commands and index row without executing
  -h, --help                 Show this help
EOF
}

FILE=""
SPACE_ID=""
INDEX_NODE=""
NAME=""
DOC_TYPE=""
VERSION="V1.0"
DATE_LABEL="$(date +%Y-%m)"
REF_NO="—"
SUMMARY=""
ATTACHMENT_NOTE="本附件与上文同源，可直接下载查看与存档。"
SKIP_VERIFY=0
DRY_RUN=0

while [ $# -gt 0 ]; do
  case "$1" in
    --file) FILE="${2:-}"; shift 2 ;;
    --space-id) SPACE_ID="${2:-}"; shift 2 ;;
    --index-node) INDEX_NODE="${2:-}"; shift 2 ;;
    --name) NAME="${2:-}"; shift 2 ;;
    --doc-type) DOC_TYPE="${2:-}"; shift 2 ;;
    --version) VERSION="${2:-}"; shift 2 ;;
    --date) DATE_LABEL="${2:-}"; shift 2 ;;
    --ref-no) REF_NO="${2:-}"; shift 2 ;;
    --summary) SUMMARY="${2:-}"; shift 2 ;;
    --attachment-note) ATTACHMENT_NOTE="${2:-}"; shift 2 ;;
    --skip-verify) SKIP_VERIFY=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$FILE" ] || [ -z "$SPACE_ID" ] || [ -z "$INDEX_NODE" ]; then
  echo "Error: --file, --space-id, and --index-node are required." >&2
  usage >&2
  exit 2
fi

if [ ! -f "$FILE" ]; then
  echo "Error: file not found: $FILE" >&2
  exit 1
fi

META_JSON=$(python3 - "$FILE" "$NAME" "$DOC_TYPE" <<'PY'
import hashlib, json, pathlib, sys
p = pathlib.Path(sys.argv[1]).resolve()
name = sys.argv[2] or p.stem
doc_type = sys.argv[3]
if not doc_type:
    ext = p.suffix.lower()
    if ext == ".docx":
        doc_type = "docx"
    elif ext == ".pptx":
        doc_type = "slides"
    else:
        doc_type = "file"
data = p.read_bytes()
print(json.dumps({
    "abs_path": str(p),
    "basename": p.name,
    "name": name,
    "doc_type": doc_type,
    "size": len(data),
    "md5": hashlib.md5(data).hexdigest(),
}, ensure_ascii=False))
PY
)

read_meta() {
  python3 -c 'import json,sys; print(json.loads(sys.argv[1])[sys.argv[2]])' "$META_JSON" "$1"
}

ABS_FILE="$(read_meta abs_path)"
BASENAME="$(read_meta basename)"
DOC_NAME="$(read_meta name)"
EFFECTIVE_TYPE="$(read_meta doc_type)"
LOCAL_SIZE="$(read_meta size)"
LOCAL_MD5="$(read_meta md5)"

case "$EFFECTIVE_TYPE" in
  docx|slides|file) ;;
  *) echo "Error: unsupported --doc-type '$EFFECTIVE_TYPE' (expected docx|slides|file)" >&2; exit 2 ;;
esac

ATTACH_MD="# 附件

## 附件一　Word 版原件

${ATTACHMENT_NOTE}"

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[DRY-RUN] file=${ABS_FILE} type=${EFFECTIVE_TYPE} size=${LOCAL_SIZE} md5=${LOCAL_MD5}"
  echo "lark-cli auth status --json --verify"
  if [ "$EFFECTIVE_TYPE" = "docx" ]; then
    echo "lark-cli drive +import --as user --file \"${ABS_FILE}\" --type docx --name \"${DOC_NAME}\" --format json"
    echo "lark-cli wiki +move --as user --obj-type docx --obj-token \"<obj_token>\" --target-space-id \"${SPACE_ID}\" --target-parent-token \"${INDEX_NODE}\" --format json"
    echo "lark-cli docs +update --as user --doc \"<obj_token>\" --command append --doc-format markdown --content \"# 附件\\n\\n## 附件一　Word 版原件\\n\\n${ATTACHMENT_NOTE}\""
    echo "lark-cli docs +media-insert --as user --doc \"<obj_token>\" --type file --file \"${ABS_FILE}\" --file-view card --format json"
    echo "lark-cli docs +fetch --as user --doc \"<obj_token>\" --detail with-ids --format json  # 查「（本文档正文完）」块并用 docs +update --command block_delete 删除"
    if [ "$SKIP_VERIFY" -eq 0 ]; then
      echo "lark-cli docs +media-download --as user --token \"<media_file_token>\" --type media --output \"/tmp/verify_${BASENAME}\" --overwrite --format json  # 比对 size=${LOCAL_SIZE} md5=${LOCAL_MD5}"
    fi
  elif [ "$EFFECTIVE_TYPE" = "slides" ]; then
    echo "lark-cli drive +import --as user --file \"${ABS_FILE}\" --type slides --name \"${DOC_NAME}\" --format json"
    echo "lark-cli wiki +move --as user --obj-type slides --obj-token \"<obj_token>\" --target-space-id \"${SPACE_ID}\" --target-parent-token \"${INDEX_NODE}\" --format json"
    echo "lark-cli drive +upload --as user --file \"${ABS_FILE}\" --name \"${BASENAME}\" --wiki-token \"${INDEX_NODE}\" --format json"
  else
    echo "lark-cli drive +upload --as user --file \"${ABS_FILE}\" --name \"${BASENAME}\" --wiki-token \"${INDEX_NODE}\" --format json"
  fi
  echo "[INDEX-ROW] | [${DOC_NAME}](<wiki_url>) | ${VERSION} | ${DATE_LABEL} | ${REF_NO} | ${SUMMARY} |"
  exit 0
fi

if ! command -v lark-cli >/dev/null 2>&1; then
  echo "Error: lark-cli not found in PATH" >&2
  exit 1
fi

lark-cli auth status --json --verify >/dev/null

json_pick() {
  python3 - "$1" <<'PY'
import json, sys
keys = sys.argv[1].split(",")
obj = json.load(sys.stdin)
def walk(x):
    if isinstance(x, dict):
        for k in keys:
            if k in x and isinstance(x[k], str) and x[k]:
                return x[k]
        for v in x.values():
            r = walk(v)
            if r:
                return r
    elif isinstance(x, list):
        for v in x:
            r = walk(v)
            if r:
                return r
    return ""
val = walk(obj)
if not val:
    raise SystemExit(f"Missing keys {keys} in lark-cli output")
print(val)
PY
}

WIKI_URL="<wiki_url>"

if [ "$EFFECTIVE_TYPE" = "docx" ]; then
  IMPORT_JSON="$(lark-cli drive +import --as user --file "$ABS_FILE" --type docx --name "$DOC_NAME" --format json)"
  OBJ_TOKEN="$(printf '%s' "$IMPORT_JSON" | json_pick "token,obj_token,document_id")"
  MOVE_JSON="$(lark-cli wiki +move --as user --obj-type docx --obj-token "$OBJ_TOKEN" --target-space-id "$SPACE_ID" --target-parent-token "$INDEX_NODE" --format json)"
  NODE_TOKEN="$(printf '%s' "$MOVE_JSON" | json_pick "node_token")"
  WIKI_URL="https://feishu.cn/wiki/${NODE_TOKEN}"

  lark-cli docs +update --as user --doc "$OBJ_TOKEN" --command append --doc-format markdown --content "$ATTACH_MD" >/dev/null
  lark-cli docs +media-insert --as user --doc "$OBJ_TOKEN" --type file --file "$ABS_FILE" --file-view card --format json >/dev/null

  FETCH_JSON="$(lark-cli docs +fetch --as user --doc "$OBJ_TOKEN" --detail with-ids --format json)"
  EVAL_INFO="$(printf '%s' "$FETCH_JSON" | python3 - <<'PY'
import json, re, sys
data = json.load(sys.stdin)
content = data.get("data", {}).get("document", {}).get("content", "")
end_ids = re.findall(r'<p\s+id="([^"]+)"[^>]*>[^<]*本文档正文完[^<]*</p>', content)
tokens = re.findall(r'<source[^>]*\btoken="([^"]+)"', content)
print(json.dumps({"end_ids": end_ids, "media_token": tokens[-1] if tokens else ""}))
PY
)"
  END_BLOCK_IDS="$(python3 -c 'import json,sys; print(",".join(json.loads(sys.argv[1])["end_ids"]))' "$EVAL_INFO")"
  MEDIA_TOKEN="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["media_token"])' "$EVAL_INFO")"

  if [ -n "$END_BLOCK_IDS" ]; then
    lark-cli docs +update --as user --doc "$OBJ_TOKEN" --command block_delete --block-id "$END_BLOCK_IDS" >/dev/null
  fi

  if [ "$SKIP_VERIFY" -eq 0 ]; then
    if [ -z "$MEDIA_TOKEN" ]; then
      echo "Error: failed to locate inserted attachment token in $OBJ_TOKEN" >&2
      exit 1
    fi
    TMP_VERIFY="$(mktemp -t "lark_verify_XXXXXX")"
    trap 'rm -f "$TMP_VERIFY"' EXIT
    lark-cli docs +media-download --as user --token "$MEDIA_TOKEN" --type media --output "$TMP_VERIFY" --overwrite --format json >/dev/null
    python3 - "$TMP_VERIFY" "$LOCAL_SIZE" "$LOCAL_MD5" <<'PY'
import hashlib, pathlib, sys
p = pathlib.Path(sys.argv[1])
data = p.read_bytes()
expected_size = int(sys.argv[2])
expected_md5 = sys.argv[3]
actual_md5 = hashlib.md5(data).hexdigest()
if len(data) != expected_size or actual_md5 != expected_md5:
    raise SystemExit(
        f"Attachment mismatch: expected size={expected_size} md5={expected_md5}, "
        f"got size={len(data)} md5={actual_md5}"
    )
print(f"Verified attachment round-trip: size={len(data)} md5={actual_md5}")
PY
  fi
elif [ "$EFFECTIVE_TYPE" = "slides" ]; then
  IMPORT_JSON="$(lark-cli drive +import --as user --file "$ABS_FILE" --type slides --name "$DOC_NAME" --format json)"
  OBJ_TOKEN="$(printf '%s' "$IMPORT_JSON" | json_pick "token,obj_token")"
  MOVE_JSON="$(lark-cli wiki +move --as user --obj-type slides --obj-token "$OBJ_TOKEN" --target-space-id "$SPACE_ID" --target-parent-token "$INDEX_NODE" --format json)"
  NODE_TOKEN="$(printf '%s' "$MOVE_JSON" | json_pick "node_token")"
  WIKI_URL="https://feishu.cn/wiki/${NODE_TOKEN}"
  lark-cli drive +upload --as user --file "$ABS_FILE" --name "$BASENAME" --wiki-token "$INDEX_NODE" --format json >/dev/null
else
  UPLOAD_JSON="$(lark-cli drive +upload --as user --file "$ABS_FILE" --name "$BASENAME" --wiki-token "$INDEX_NODE" --format json)"
  echo "$UPLOAD_JSON" >/dev/null
fi

echo "Published: ${DOC_NAME} (${EFFECTIVE_TYPE}) -> ${WIKI_URL}"
echo "Index row: | [${DOC_NAME}](${WIKI_URL}) | ${VERSION} | ${DATE_LABEL} | ${REF_NO} | ${SUMMARY} |"
