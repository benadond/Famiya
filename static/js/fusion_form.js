function updateSubmitButtonState() {
    var check = document.getElementById('confirm_differences');
    var btn = document.getElementById('btn-submit-fusion');
    if (btn && check) {
        btn.disabled = !check.checked;
    }
}
