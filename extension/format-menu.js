const ytmdFormatMenu = (() => {
  const FORMATS = {
    original: ["format_original", "format_original_summary"],
    opus: ["format_opus", "format_no_reencoding"],
    m4a: ["format_m4a", "format_no_reencoding"],
    mp3: ["format_mp3", "format_mp3_summary"],
  };
  let active;

  function close(restoreFocus = false) {
    if (!active) return;
    const { anchor, panel, cleanup } = active;
    active = null;
    anchor.setAttribute("aria-expanded", "false");
    panel.remove();
    cleanup();
    if (restoreFocus && anchor.isConnected) anchor.focus({ preventScroll: true });
  }

  async function open(anchor, { mount, load, choose }) {
    if (active?.anchor === anchor) {
      close();
      return;
    }
    close();

    const panel = document.createElement("section");
    panel.className = "ytmd-format-menu";
    panel.setAttribute("aria-label", chrome.i18n.getMessage("format_menu_label"));
    const message = document.createElement("p");
    message.setAttribute("role", "status");
    message.textContent = chrome.i18n.getMessage("checking_formats");
    panel.append(message);
    (mount ?? document.body).append(panel);
    if (!mount) panel.classList.add("ytmd-format-menu-floating");
    anchor.setAttribute("aria-expanded", "true");

    function position() {
      if (mount) return;
      if (!anchor.isConnected) {
        close();
        return;
      }
      const rect = anchor.getBoundingClientRect();
      const left = Math.max(8, Math.min(rect.right - panel.offsetWidth, innerWidth - panel.offsetWidth - 8));
      const below = rect.bottom + 6;
      const above = rect.top - panel.offsetHeight - 6;
      const top = below + panel.offsetHeight <= innerHeight - 8 ? below : above;
      panel.style.left = left + "px";
      panel.style.top = Math.max(8, top) + "px";
    }

    function dismissOutside(event) {
      if (!panel.contains(event.target) && !anchor.contains(event.target)) close();
    }

    function dismissOnEscape(event) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      close(true);
    }

    document.addEventListener("pointerdown", dismissOutside, true);
    document.addEventListener("keydown", dismissOnEscape, true);
    window.addEventListener("resize", position);
    document.addEventListener("scroll", position, true);
    active = {
      anchor, panel,
      cleanup() {
        document.removeEventListener("pointerdown", dismissOutside, true);
        document.removeEventListener("keydown", dismissOnEscape, true);
        window.removeEventListener("resize", position);
        document.removeEventListener("scroll", position, true);
      },
    };
    position();

    try {
      const result = await load();
      if (active?.panel !== panel) return;
      if (!result?.accepted || !result.formats?.length) {
        throw new Error(result?.detail || chrome.i18n.getMessage("no_formats"));
      }
      message.remove();
      let first;
      let preferred;
      for (const format of result.formats) {
        const labels = FORMATS[format.id];
        if (!labels) continue;
        const [titleKey, descriptionKey] = labels;
        const option = document.createElement("button");
        option.type = "button";
        const label = document.createElement("span");
        label.textContent = chrome.i18n.getMessage(titleKey);
        const detail = document.createElement("small");
        const codec = format.codec?.toUpperCase();
        const container = format.container?.toUpperCase();
        detail.textContent = format.id === "original" && codec && container
          ? chrome.i18n.getMessage("original_format_detail", [codec, container])
          : chrome.i18n.getMessage(descriptionKey);
        option.append(label, detail);
        option.addEventListener("click", (event) => {
          if (!event.isTrusted) return;
          close(true);
          void choose(result, format.id);
        });
        if (format.id === result.preferred) {
          preferred = option;
          option.classList.add("ytmd-format-preferred");
        }
        first ??= option;
        panel.append(option);
      }
      if (!first) throw new Error(chrome.i18n.getMessage("no_formats"));
      position();
      if (document.activeElement === anchor) (preferred ?? first).focus({ preventScroll: true });
    } catch (error) {
      if (active?.panel !== panel) return;
      message.textContent = error.message;
      message.classList.add("ytmd-format-error");
      panel.replaceChildren(message);
      position();
    }
  }
  return { open, close };
})();
