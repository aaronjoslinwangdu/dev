# Add Homebrew on a fresh login shell if it isn't already on PATH.
if ! command -v brew >/dev/null 2>&1; then
  if [[ -x /opt/homebrew/bin/brew ]]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  elif [[ -x /usr/local/bin/brew ]]; then
    eval "$(/usr/local/bin/brew shellenv)"
  fi
fi

# git info
autoload -Uz vcs_info
precmd() { vcs_info }
zstyle ':vcs_info:git:*' formats '%F{magenta}(%b) '
setopt PROMPT_SUBST

# prompt format
PS1='%F{blue}%n@%m ${vcs_info_msg_0_}%F{green}%~
%F{green}>>%F{white} '

# ls colors
export LS_COLORS="cxfxcxdxbxegedabagacadah"

# aliases
alias lg='lazygit'
alias ls="ls --color=always"

# zsh plugins (optional when doing a config-only install)
if command -v brew >/dev/null 2>&1; then
  _dev_antigen="$(brew --prefix)/share/antigen/antigen.zsh"
  if [[ -r "$_dev_antigen" ]]; then
    source "$_dev_antigen"
    antigen bundle jeffreytse/zsh-vi-mode
    antigen apply
  fi
  unset _dev_antigen
fi
