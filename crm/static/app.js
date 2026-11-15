const menuToggle = document.querySelector(".menu-toggle");
if (menuToggle) {
  menuToggle.addEventListener("click", () => {
    menuToggle.setAttribute(
      "aria-expanded",
      String(menuToggle.getAttribute("aria-expanded") !== "true"),
    );
  });
}
document.querySelectorAll("[data-back]").forEach((button) => {
  button.addEventListener("click", () => window.history.back());
});
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});
document.querySelectorAll("[data-view]").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll("[data-view]").forEach((control) => {
      const selected = control === button;
      control.setAttribute("aria-pressed", String(selected));
      document.getElementById(control.dataset.view).hidden = !selected;
    });
  });
});
const companyChoice = document.getElementById("company-choice");
if (companyChoice) {
  const updateCompany = () => {
    const create = companyChoice.value === "0";
    const fields = document.getElementById("new-company");
    fields.hidden = !create;
    fields.querySelectorAll("input").forEach((input) => {
      input.disabled = !create;
      input.required = create && input.name !== "phone";
    });
  };
  companyChoice.addEventListener("change", updateCompany);
  updateCompany();
}
document.querySelectorAll(".proposal-form").forEach((form) => {
  const lines = form.querySelector(".quote-lines");
  const recalculate = () => {
    let subtotal = 0;
    lines.querySelectorAll(".quote-line").forEach((line) => {
      subtotal +=
        Number(line.querySelector('[name="quantity"]').value) *
        Number(line.querySelector('[name="price"]').value);
    });
    const discount = Number(form.querySelector('[name="discount"]').value);
    form.querySelector(".quote-value").textContent = new Intl.NumberFormat(
      "ru-RU",
      {
        style: "currency",
        currency: "RUB",
      },
    ).format((subtotal * (100 - discount)) / 100);
    lines.querySelectorAll(".remove-line").forEach((button) => {
      button.disabled = lines.children.length === 1;
    });
  };
  form.querySelector(".add-line").addEventListener("click", () => {
    if (lines.children.length >= 30) return;
    const line = lines.firstElementChild.cloneNode(true);
    line.querySelectorAll("input").forEach((input) => {
      input.value = input.name === "quantity" ? "1" : "";
    });
    lines.appendChild(line);
    line.querySelector("input").focus();
    recalculate();
  });
  lines.addEventListener("click", (event) => {
    if (event.target.closest(".remove-line") && lines.children.length > 1) {
      event.target.closest(".quote-line").remove();
      recalculate();
    }
  });
  form.addEventListener("input", recalculate);
  recalculate();
});
function showFormError(form, message) {
  const summary = document.createElement("p");
  summary.className = "form-errors";
  summary.setAttribute("role", "alert");
  summary.textContent = message;
  form.prepend(summary);
  summary.scrollIntoView({ block: "nearest" });
}

document.querySelectorAll('form[method="post"]').forEach((form) => {
  form.addEventListener("submit", async (event) => {
    if (event.defaultPrevented) return;
    event.preventDefault();
    if (form.dataset.sending) return;
    form.dataset.sending = "1";

    form.querySelectorAll(".form-errors, .field-error").forEach((node) => node.remove());
    form.querySelectorAll("[aria-invalid]").forEach((node) => node.removeAttribute("aria-invalid"));

    const body = new FormData(form);
    if (event.submitter?.name) body.append(event.submitter.name, event.submitter.value);
    const enabledButtons = form.querySelectorAll("button:enabled");
    enabledButtons.forEach((button) => { button.disabled = true; });

    try {
      const response = await fetch(form.action || location.href, {
        method: "POST",
        body,
        headers: { "X-Requested-With": "fetch" },
      });
      if (response.ok) {
        if (response.redirected) location.assign(response.url);
        else location.reload();
        return;
      }

      let detail = "Не удалось сохранить. Проверьте данные и повторите попытку.";
      const contentType = response.headers.get("content-type") || "";
      if (contentType.includes("application/json")) {
        const data = await response.json();
        detail = data.detail || detail;
        for (const [name, errors] of Object.entries(data.fields || {})) {
          const input = form.elements.namedItem(name);
          if (!(input instanceof HTMLElement)) continue;
          input.setAttribute("aria-invalid", "true");
          const note = document.createElement("small");
          note.className = "field-error";
          note.textContent = errors.join(" ");
          input.after(note);
        }
      } else {
        const doc = new DOMParser().parseFromString(await response.text(), "text/html");
        detail = doc.querySelector(".error, .errorlist")?.textContent || detail;
      }
      showFormError(form, detail);
    } catch {
      showFormError(form, "Нет связи с сервером. Введённые данные сохранены в форме.");
    } finally {
      delete form.dataset.sending;
      enabledButtons.forEach((button) => { button.disabled = false; });
    }
  });
});

document.querySelector("[data-print]")?.addEventListener("click", () => window.print());
