(function () {
    'use strict';

    var items = document.querySelectorAll('[data-reveal]');

    function showAll() {
        for (var i = 0; i < items.length; i += 1) {
            items[i].classList.add('is-visible');
        }
    }

    if (!('IntersectionObserver' in window)) {
        showAll();
        return;
    }

    var observer = new IntersectionObserver(function (entries, obs) {
        entries.forEach(function (entry) {
            if (entry.isIntersecting) {
                entry.target.classList.add('is-visible');
                obs.unobserve(entry.target);
            }
        });
    }, {
        threshold: 0.08,
        rootMargin: '0px 0px -40px 0px',
    });

    items.forEach(function (item) {
        observer.observe(item);
    });

    // Lo que ya está en pantalla se revela en el primer frame, sin esperar al observer.
    requestAnimationFrame(function () {
        items.forEach(function (item) {
            if (item.getBoundingClientRect().top < window.innerHeight + 40) {
                item.classList.add('is-visible');
            }
        });
    });

    var thumbs = document.querySelectorAll('[data-gallery-thumbs] .gallery-thumb');
    var current = document.querySelector('[data-gallery-current]');

    thumbs.forEach(function (thumb) {
        thumb.addEventListener('click', function () {
            if (current) {
                current.src = thumb.getAttribute('data-src');
                current.alt = thumb.getAttribute('data-alt') || '';
            }
            thumbs.forEach(function (t) {
                t.classList.toggle('is-active', t === thumb);
                t.setAttribute('aria-pressed', t === thumb ? 'true' : 'false');
            });
        });
    });

    // Welcome note: shown once per browsing session.
    var toast = document.getElementById('welcome-toast');
    if (toast) {
        var storageKey = 'pep-welcome-seen';
        var seen = false;
        try {
            seen = sessionStorage.getItem(storageKey) === '1';
        } catch (error) {
            seen = false;
        }

        function dismissWelcome() {
            toast.hidden = true;
            try {
                sessionStorage.setItem(storageKey, '1');
            } catch (error) {
                // Storage may be unavailable; the message still closes.
            }
        }

        if (seen) {
            toast.hidden = true;
        } else {
            var closeButton = toast.querySelector('.welcome-toast-close');
            if (closeButton) {
                closeButton.addEventListener('click', dismissWelcome);
            }
            window.setTimeout(dismissWelcome, 9000);
        }
    }

    // Quick add: keep the customer on the listing and confirm visually.
    var toastTimer;

    function showQuickToast(message) {
        var previous = document.querySelector('.quick-add-toast');
        if (previous && previous.parentNode) {
            previous.parentNode.removeChild(previous);
        }

        var bubble = document.createElement('div');
        bubble.className = 'quick-add-toast';
        bubble.setAttribute('role', 'status');

        var icon = document.createElement('i');
        icon.className = 'fa-solid fa-circle-check';
        icon.setAttribute('aria-hidden', 'true');

        var text = document.createElement('span');
        text.textContent = message;

        bubble.appendChild(icon);
        bubble.appendChild(text);
        document.body.appendChild(bubble);

        window.clearTimeout(toastTimer);
        toastTimer = window.setTimeout(function () {
            bubble.classList.add('is-leaving');
            window.setTimeout(function () {
                if (bubble.parentNode) {
                    bubble.parentNode.removeChild(bubble);
                }
            }, 260);
        }, 2600);
    }

    function bumpCartCount() {
        var counter = document.querySelector('.cart-count');
        if (!counter) {
            return;
        }
        counter.classList.remove('is-bumping');
        void counter.offsetWidth;
        counter.classList.add('is-bumping');
        window.setTimeout(function () {
            counter.classList.remove('is-bumping');
        }, 500);
    }

    document.querySelectorAll('[data-quick-add]').forEach(function (form) {
        var button = form.querySelector('[data-quick-add-btn]');
        if (!button) {
            return;
        }
        var originalLabel = button.innerHTML;

        form.addEventListener('submit', function (event) {
            if (button.disabled) {
                event.preventDefault();
                return;
            }
            event.preventDefault();
            button.disabled = true;

            fetch(form.action, {
                method: 'POST',
                body: new FormData(form),
                credentials: 'same-origin',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json'
                }
            }).then(function (response) {
                if (!response.ok) {
                    throw new Error('quick-add failed');
                }
                return response.json();
            }).then(function (data) {
                if (!data.ok) {
                    throw new Error('quick-add failed');
                }
                button.innerHTML = '<i class="fa-solid fa-check" aria-hidden="true"></i> '
                    + (button.getAttribute('data-added-text') || 'OK');
                button.classList.add('is-added');

                var counter = document.querySelector('.cart-count');
                if (counter) {
                    counter.textContent = String(data.count);
                }
                bumpCartCount();
                showQuickToast(data.message);

                window.setTimeout(function () {
                    button.innerHTML = originalLabel;
                    button.classList.remove('is-added');
                    button.disabled = false;
                }, 1800);
            }).catch(function () {
                button.disabled = false;
                form.submit();
            });
        });
    });

    // Checkout: validate as the customer types, without replacing native validation.
    document.querySelectorAll('.checkout-form .field input, .checkout-form .field textarea')
        .forEach(function (input) {
            function validate() {
                var wrapper = input.closest('.field');
                if (!wrapper) {
                    return;
                }
                if (!input.value.trim()) {
                    wrapper.classList.remove('is-valid', 'is-invalid');
                    return;
                }
                if (input.checkValidity()) {
                    wrapper.classList.add('is-valid');
                    wrapper.classList.remove('is-invalid');
                } else {
                    wrapper.classList.add('is-invalid');
                    wrapper.classList.remove('is-valid');
                }
            }
            input.addEventListener('input', validate);
            input.addEventListener('blur', validate);
            if (input.value) {
                validate();
            }
        });

    var printButton = document.querySelector('[data-print]');
    if (printButton) {
        printButton.addEventListener('click', function () {
            window.print();
        });
    }
}());
