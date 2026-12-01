(function () {
    'use strict';

    var forms = document.querySelectorAll('.cart-qty-form[data-cart-auto]');
    if (!forms.length) {
        return;
    }

    function setText(selector, value) {
        var node = document.querySelector(selector);
        if (node) {
            node.textContent = value;
        }
    }

    forms.forEach(function (form) {
        var input = form.querySelector('input[name="qty"]');
        var button = form.querySelector('button[type="submit"]');
        var status = form.querySelector('[data-cart-status]');
        if (!input) {
            return;
        }

        // With JavaScript the change is saved automatically; the button stays
        // in the HTML as a fallback for browsers without JS.
        if (button) {
            button.hidden = true;
        }

        var timer;
        var statusTimer;
        var busy = false;
        var lastValue = input.value;

        function update() {
            var value = input.value.trim();
            if (!value || busy || value === lastValue) {
                return;
            }

            var previousValue = lastValue;
            lastValue = value;
            busy = true;
            if (status) {
                status.textContent = '';
            }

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
                    throw new Error('cart update failed');
                }
                return response.json();
            }).then(function (data) {
                if (!data.ok) {
                    throw new Error('cart update failed');
                }

                if (data.removed || Number(input.value) <= 0) {
                    window.location.reload();
                    return;
                }

                var item = form.closest('[data-cart-item]');
                var lineTotal = item ? item.querySelector('[data-line-total]') : null;
                if (lineTotal) {
                    lineTotal.textContent = data.line_total;
                }

                setText('[data-cart-count]', data.count);
                setText('[data-cart-items]', data.count);
                setText('[data-cart-subtotal]', data.subtotal);
                setText('[data-cart-total]', data.total);

                var savingsRow = document.querySelector('[data-cart-savings-row]');
                if (savingsRow) {
                    savingsRow.hidden = !data.has_savings;
                    setText('[data-cart-savings]', '-' + data.savings);
                }

                var couponRow = document.querySelector('[data-coupon-row]');
                if (couponRow) {
                    couponRow.hidden = !data.has_coupon;
                    setText('[data-coupon-code-iface]', data.coupon_code);
                    setText('[data-coupon-amount-iface]', '-' + data.coupon_discount);
                    setText('[data-coupon-amount]', '-' + data.coupon_discount);
                }

                var pointsRow = document.querySelector('[data-points-row]');
                if (pointsRow) {
                    pointsRow.hidden = !data.points_used;
                    setText('[data-points-used-iface]', '(' + data.points_used + ')');
                    setText('[data-points-amount-iface]', '-' + data.points_discount);
                    setText('[data-points-amount]', '-' + data.points_discount);
                }

                var pointsInput = document.querySelector('[data-points-input]');
                if (pointsInput) {
                    pointsInput.max = data.max_points;
                    pointsInput.value = data.points_used;
                }

                input.value = data.qty;
                lastValue = String(data.qty);
                if (status) {
                    status.textContent = status.getAttribute('data-saved-text') || '';
                    window.clearTimeout(statusTimer);
                    statusTimer = window.setTimeout(function () {
                        status.textContent = '';
                    }, 2000);
                }
            }).catch(function () {
                lastValue = previousValue;
                if (status) {
                    status.textContent = status.getAttribute('data-error-text') || '';
                }
                // Let the customer retry with the classic button.
                if (button) {
                    button.hidden = false;
                }
            }).then(function () {
                busy = false;
            });
        }

        input.addEventListener('input', function () {
            window.clearTimeout(timer);
            timer = window.setTimeout(update, 400);
        });

        input.addEventListener('change', function () {
            window.clearTimeout(timer);
            update();
        });
    });
}());
