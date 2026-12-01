(function () {
    'use strict';

    var form = document.querySelector('.checkout-form[data-stripe-enabled="true"]');
    var paymentBlock = document.getElementById('payment-block');
    var paymentElementHolder = document.getElementById('payment-element');
    var payButton = document.getElementById('pay-button');
    var payLabel = document.getElementById('pay-button-label');
    var messageBox = document.getElementById('payment-message');

    if (!form || !paymentBlock || !paymentElementHolder || !payButton) {
        return;
    }

    var publishableKey = form.getAttribute('data-publishable-key') || '';
    if (!publishableKey || typeof Stripe === 'undefined') {
        return;
    }

    var stripe;
    try {
        stripe = Stripe(publishableKey);
    } catch (error) {
        return;
    }

    var strings = {
        startError: form.getAttribute('data-error-start') || 'Could not start the payment.',
        verifyError: form.getAttribute('data-error-verify') || 'Payment could not be verified.',
        incomplete: form.getAttribute('data-error-incomplete') || 'Payment not completed yet.',
        processing: payButton.getAttribute('data-processing-text') || 'Processing…',
        pay: payLabel.textContent.trim(),
    };

    var elements = null;
    var statusUrl = '';
    var returnUrl = window.location.href;
    var submitButton = form.querySelector('.checkout-submit');

    function csrfToken() {
        var input = form.querySelector('input[name="csrfmiddlewaretoken"]');
        return input ? input.value : '';
    }

    function showMessage(text, isError) {
        messageBox.textContent = text || '';
        messageBox.classList.toggle('is-error', Boolean(isError));
    }

    function setBusy(busy) {
        if (submitButton) {
            submitButton.disabled = busy;
        }
        payButton.disabled = busy;
        payLabel.textContent = busy ? strings.processing : strings.pay;
    }

    function parseError(response, fallback) {
        return response.json().then(function (data) {
            return data.error || fallback;
        }).catch(function () {
            return fallback;
        });
    }

    form.addEventListener('submit', function (event) {
        // Keeping the manual button lets customers pay later if they prefer.
        if (new FormData(form).has('manual')) {
            return;
        }

        event.preventDefault();
        showMessage('', false);
        setBusy(true);

        fetch(form.action, {
            method: 'POST',
            body: new FormData(form),
            credentials: 'same-origin',
            headers: {
                'X-Requested-With': 'XMLHttpRequest',
                'Accept': 'application/json',
            },
        }).then(function (response) {
            if (!response.ok) {
                return parseError(response, strings.startError).then(function (error) {
                    throw new Error(error);
                });
            }
            return response.json();
        }).then(function (data) {
            if (!data.ok || !data.client_secret) {
                throw new Error(data.error || strings.startError);
            }

            statusUrl = data.status_url || statusUrl;
            returnUrl = data.return_url || returnUrl;
            form.hidden = true;
            paymentBlock.hidden = false;

            elements = stripe.elements({clientSecret: data.client_secret});
            var paymentElement = elements.create('payment', {layout: 'tabs'});
            paymentElement.mount(paymentElementHolder);
            paymentElement.on('change', function (change) {
                if (change.error) {
                    showMessage(change.error.message, true);
                } else {
                    showMessage('', false);
                }
            });

            var reduceMotion = window.matchMedia
                && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            paymentBlock.scrollIntoView({
                behavior: reduceMotion ? 'auto' : 'smooth',
                block: 'center',
            });
            setBusy(false);
        }).catch(function (error) {
            showMessage(error.message || strings.startError, true);
            setBusy(false);
        });
    });

    payButton.addEventListener('click', function () {
        if (!elements) {
            return;
        }

        showMessage('', false);
        setBusy(true);

        stripe.confirmPayment({
            elements: elements,
            confirmParams: {return_url: returnUrl},
            redirect: 'if_required',
        }).then(function (result) {
            if (result.error) {
                throw new Error(result.error.message);
            }
            var intent = result.paymentIntent;
            if (!intent || intent.status !== 'succeeded') {
                showMessage(strings.incomplete, true);
                setBusy(false);
                return null;
            }

            return fetch(statusUrl, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'X-CSRFToken': csrfToken(),
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json',
                },
            }).then(function (response) {
                if (!response.ok) {
                    return parseError(response, strings.verifyError).then(function (error) {
                        throw new Error(error);
                    });
                }
                return response.json();
            }).then(function (data) {
                if (!data.ok || !data.redirect) {
                    throw new Error(strings.verifyError);
                }
                window.location.assign(data.redirect);
                return true;
            });
        }).catch(function (error) {
            showMessage(error.message || strings.verifyError, true);
            setBusy(false);
        });
    });
}());
