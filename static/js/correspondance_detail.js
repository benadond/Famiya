(function() {
    var token = document.querySelector('meta[name="csrf-token"]');
    if (!token) return;
    document.querySelectorAll('form[method="POST"], form[method="post"]').forEach(function(form) {
        if (!form.querySelector('input[name="csrf_token"]')) {
            var inp = document.createElement('input');
            inp.type = 'hidden';
            inp.name = 'csrf_token';
            inp.value = token.getAttribute('content');
            form.appendChild(inp);
        }
    });
})();
