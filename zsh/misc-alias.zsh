#!/usr/bin/env zsh

# /!\ PUBLIC do NOT commit sensitive stuff (ssh pwd etc) /!\

# Never make an alias dependent of another one, only rename

agpl(){
    # if no LICENCE or LICENSE in current current directory
    if [ ! -f LICENSE ] && [ ! -f LICENCE ]
    then
        cp ~/Github/scripts/LICENSE LICENSE
    else
        echo "LICENSE or LICENCE file already exists, aborting"
    fi

}
alias clippy-loc="~/Github/rust-clippy/target/debug/cargo-clippy"
alias dea="deactivate"
alias del-venv="rm -rf venv/"
alias lg="lazygit"
alias ls="ls -Gp"
minify() {
  if [ -z "$1" ]; then
    echo "Usage: minify input.(mov|mp4|...|png|jpg|...) [output]"
    return 1
  fi

  input="$1"
  ext="${${input##*.}:l}"

  case "$ext" in
    mp4|mov|avi|mkv|webm|m4v|flv|wmv|mpg|mpeg)
      output="${2:-${input%.*}.mp4}"
      ffmpeg -i "$input" \
        -c:v libx264 -crf 34 -preset veryfast \
        -vf "scale=1280:-2" \
        -c:a aac -b:a 64k \
        -movflags +faststart \
        "$output"
      ;;
    png|jpg|jpeg|gif|bmp|tiff|tif|webp|heic|heif)
      output="${2:-${input%.*}_minified.jpeg}"
      magick "$input" -sampling-factor 4:4:4 -quality 10 "$output"
      ;;
    pdf)
      output="${2:-${input%.*}_minified.pdf}"
      magick -density 150 "$input" -quality 50 "$output"
      ;;
    *)
      echo "Unsupported file type: .$ext"
      return 1
      ;;
  esac
}
audio-only() {
  if [ -z "$1" ]; then
    echo "Usage: audio-only input.(mov|mp4|...|mkv|webm|...) [output]"
    return 1
  fi

  input="$1"
  ext="${${input##*.}:l}"

  case "$ext" in
    mp4|mov|avi|mkv|webm|m4v|flv|wmv|mpg|mpeg)
      local codec
      codec="$(ffprobe -v error -select_streams a:0 -show_entries stream=codec_name -of default=nw=1:nk=1 "$input")" || return 1
      local out_ext
      case "$codec" in
        aac) out_ext=m4a ;;
        mp3) out_ext=mp3 ;;
        opus) out_ext=opus ;;
        vorbis) out_ext=ogg ;;
        flac) out_ext=flac ;;
        pcm_*) out_ext=wav ;;
        *) out_ext=mka ;;
      esac
      output="${2:-${input%.*}.$out_ext}"
      ffmpeg -i "$input" -vn -c:a copy "$output"
      ;;
    *)
      echo "Unsupported file type: .$ext"
      return 1
      ;;
  esac
}
alias extract-audio="audio-only"
# https://github.com/romkatv/powerlevel10k#weird-things-happen-after-typing-source-zshrc
# https://stackoverflow.com/questions/56284264/recommended-method-for-reloading-zshrc-source-vs-exec#56303297
# With exec, all (unexported) variables in your shell are lost
alias modif="subl --new-window --wait ~/Github/scripts/zsh/* ~/Github/scripts && exec zsh" # https://github.com/sublimehq/sublime_text/issues/4740
alias modif-p="subl --wait ~/.zshrc && exec zsh"
alias modif-ssh="subl --wait ~/.ssh/config && exec zsh"
alias mongo="mongosh"
alias path="realpath"
alias profile="python3 -m cProfile -s tottime"
alias pip='echo "USING PIP3" && pip3'
pip3(){
    if [[ "$1" == "install" ]]
    then
        if [ -z "$VIRTUAL_ENV" ]
        then
            echo "Not running in a venv, ABORTING"
        else
            python3 -m pip $@
        fi
    else
        python3 -m pip $@
    fi
} 
alias py="python"
alias py3="python3"
alias ssh-keygen="ssh-keygen -t ed25519 -C Sol"
s(){
    local project="$(ls | grep .sublime-project)"
    if [ -z $@ ]
    then
        if [ -z "${project}" ] # check if empty string https://stackoverflow.com/questions/21274178/how-to-check-for-empty-string-in-ksh#21279027
        then
            echo "No Sublime Project found"
            subl .
        else
            echo "Sublime Project: $project found"
            subl --project "$project"
        fi
    else
        subl $@
    fi
}
tm() {

  local SESSION_NAME=$1
  # if session name is not none, no name
  if [ -z "$SESSION_NAME" ]
  then
    tmux new-session -d
  else
    tmux new-session -s "$SESSION_NAME" -d
  fi
  tmux split-window -d
  tmux split-window -d

  if [ -z "$SESSION_NAME" ]
  then
    tmux attach-session
  else
    tmux attach-session -t "$SESSION_NAME"
  fi
}
alias s-h="subl ~/.zsh_history"
venv(){
    source venv/bin/activate
    if (( $? )) # https://stackoverflow.com/a/43481571/11955835
    then
        echo "No venv found, creating one..."
        python3 -m venv venv --upgrade-deps # thanks 3.9
        source venv/bin/activate
    fi
}
v(){ # vibe, tmux in tmux: top pane runs the agent, bottom one-line pane to interact with sublime
    local SESSION_NAME="vibe-$(date +%s)"
    local RUN_COMMAND="uv --project \"$HOME/Github/call-my-agent\" run call-my-agent run $*"

    tmux new-session -d -s "$SESSION_NAME"
    tmux send-keys -t "$SESSION_NAME".1 "$RUN_COMMAND" C-m
    tmux split-window -v -t "$SESSION_NAME".1
    tmux resize-pane -t "$SESSION_NAME".2 -y 1
    tmux set-hook -t "$SESSION_NAME".1 window-resized "resize-pane -t \"$SESSION_NAME\".2 -y 1"
    tmux select-pane -t "$SESSION_NAME".1
    if [[ -n "$TMUX" ]]; then
        tmux switch-client -t "$SESSION_NAME"
    else
        tmux attach-session -t "$SESSION_NAME"
    fi
}
vb(){ # vibe backup
    bash -lc "$("$HOME/Github/agent-en-place/agent-en-place" $1)"
}
_watermark_tile() {
    local text="$1"
    local output="$2"
    local font
    local font_args=()
    if font=$(_watermark_font); then
        font_args=(-font "$font")
    fi
    magick -background none "${font_args[@]}" -fill 'rgba(255,0,0,0.35)' \
        -pointsize 60 label:"$text" -trim +repage -rotate -45 \
        -trim +repage -bordercolor none -border 20 "$output"
}

_watermark_fill() {
    local input="$1"
    local tile="$2"
    local output="$3"
    local temp_dir="$4"
    local color_type=2
    case "$(magick "$input" -format '%A' info:)" in
        Undefined|False) color_type=2 ;;
        *) color_type=6 ;;
    esac
    local base="$temp_dir/base.png"
    if ! magick "$input" -define png:color-type=$color_type "$base"; then
        return 1
    fi
    local dims
    dims=$(magick identify -format '%wx%h' "$base")
    magick "$base" \( -size "$dims" tile:"$tile" \) -compose Over -composite "$output"
}

# watermark image.png "Watermark Text"
watermark(){
    local IMAGE="$1"
    local WATERMARK_TEXT="$2"

    if [ -z "$IMAGE" ] || [ -z "$WATERMARK_TEXT" ]; then
        echo "Usage: watermark <image> <watermark text>"
        return 1
    fi
    if [ ! -f "$IMAGE" ]; then
        echo "File not found: $IMAGE"
        return 1
    fi
    if ! command -v magick &> /dev/null; then
        echo "ImageMagick not found, please install it first."
        return 1
    fi

    local output_image="$(dirname "$IMAGE")/${WATERMARK_TEXT// /}$(basename "$IMAGE")"
    local temp_dir
    temp_dir=$(mktemp -d) || return 1

    if ! _watermark_tile "$WATERMARK_TEXT" "$temp_dir/tile.png"; then
        echo "Failed to build watermark"
        rm -rf "$temp_dir"
        return 1
    fi

    if ! _watermark_fill "$IMAGE" "$temp_dir/tile.png" "$output_image" "$temp_dir"; then
        echo "Failed to watermark image"
        rm -rf "$temp_dir"
        return 1
    fi

    rm -rf "$temp_dir"
    echo "Watermarked image saved as $output_image"
}

_watermark_font() {
    local f
    for f in \
        /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf \
        /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf \
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" \
        /System/Library/Fonts/Supplemental/Arial.ttf \
        /System/Library/Fonts/Helvetica.ttc; do
        [[ -r "$f" ]] && { print -r -- "$f"; return 0 }
    done
    return 1
}

watermark-pdf() {
    local input_pdf="$1"
    local watermark_text="$2"

    if [ -z "$input_pdf" ] || [ -z "$watermark_text" ]; then
        echo "Usage: watermark-pdf <file.pdf> <watermark text>"
        return 1
    fi
    if [ ! -f "$input_pdf" ]; then
        echo "File not found: $input_pdf"
        return 1
    fi
    if ! command -v magick &> /dev/null; then
        echo "ImageMagick not found, please install it first."
        return 1
    fi

    local output_pdf="$(dirname "$input_pdf")/${watermark_text// /}$(basename "$input_pdf")"
    local temp_dir
    temp_dir=$(mktemp -d) || return 1

    local density=150

    if ! magick -density "$density" "$input_pdf" "$temp_dir/page_%04d.png"; then
        echo "Failed to read PDF (is Ghostscript installed?)"
        rm -rf "$temp_dir"
        return 1
    fi

    if ! _watermark_tile "$watermark_text" "$temp_dir/tile.png"; then
        echo "Failed to build watermark"
        rm -rf "$temp_dir"
        return 1
    fi

    local page
    for page in "$temp_dir"/page_*.png; do
        _watermark_fill "$page" "$temp_dir/tile.png" "$temp_dir/wm_$(basename "$page")" "$temp_dir" || continue
    done

    magick "$temp_dir"/wm_page_*.png "$output_pdf"
    rm -rf "$temp_dir"

    echo "Watermarked PDF saved as $output_pdf"
}

# Watermark all files in a directory
watermark-dir(){
    local DIR="$1"
    local WATERMARK_TEXT="$2"

    if [ ! -d "$DIR" ]; then
        echo "Directory not found!"
        return 1
    fi

    if [ -z "$WATERMARK_TEXT" ]; then
        echo "Usage: watermark-dir <directory> <watermark text>"
        return 1
    fi

    for FILE in "$DIR"/*; do
        if [ -f "$FILE" ]; then
            watermark "$FILE" "$WATERMARK_TEXT"
        fi
    done

    echo "All files in $DIR have been watermarked."
}