document.addEventListener("DOMContentLoaded", () => {
  const fileInputs = document.querySelectorAll("input[type='file']");
  fileInputs.forEach((input) => {
    input.addEventListener("change", () => {
      if (input.files.length > 0) {
        input.title = `已选择：${input.files[0].name}`;
      }
    });
  });
});
