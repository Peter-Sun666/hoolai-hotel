const form = document.querySelector('#register-form');
const password = document.querySelector('#password');
const confirm = document.querySelector('#confirm');
const feedback = document.querySelector('#password-feedback');

function checkPasswords() {
  if (confirm.value && confirm.value !== password.value) {
    feedback.textContent = 'Passwords must match.';
    return false;
  }
  feedback.textContent = '';
  return true;
}

password.addEventListener('input', checkPasswords);
confirm.addEventListener('input', checkPasswords);
form.addEventListener('submit', function (event) {
  if (!checkPasswords()) {
    event.preventDefault();
    confirm.focus();
  }
});
