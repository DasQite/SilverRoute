const sizeButton = document.querySelector(".font");
function fontSize(big) {
  document.documentElement.classList.toggle("big", big);
  sizeButton.setAttribute("aria-pressed", String(big));
  sizeButton.setAttribute("aria-label", big ? "Обычный шрифт" : "Увеличить шрифт");
  sizeButton.title = sizeButton.getAttribute("aria-label");
  sizeButton.lastChild.textContent = big ? "−" : "+";
}
sizeButton.hidden = false;
try {fontSize(localStorage.getItem("large")==="yes");} catch {}
sizeButton.onclick = () => {
  const big = !document.documentElement.classList.contains("big");
  fontSize(big);
  try {localStorage.setItem("large",big ? "yes":"no");} catch {}
};
for (const button of document.querySelectorAll(".copy")) {
  button.hidden = false;
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      button.textContent = "Скопировано";
    } catch {
      const field = button.parentElement.previousElementSibling.querySelector("input");
      field.select();
      button.textContent = "Нажмите Ctrl+C";
    }
  };
}
