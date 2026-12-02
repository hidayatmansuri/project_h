/**
 * passgen.js — Vanilla JS interactive controller for PassGen Studio.
 * Zero external dependencies. Progressively enhances the server-rendered form.
 * - Instant AJAX generation via /passgen/api/generate/ (CSPRNG on server)
 * - Syntax-colored password rendering (letters / digits / symbols)
 * - Live entropy, crack-time, and ProjectAuth policy meter
 * - 1-tap presets, 4 mode tabs (Random, Passphrase, Fortifier, PIN), Batch x5
 * - Clipboard copy with optional 30-second auto-clear countdown
 * - In-memory session history (last 10 items, never persisted to storage)
 * - Zero-network local Strength Auditor
 * - Keyboard shortcuts: R (regenerate), C (copy) when not focused in an input
 */
(function () {
    "use strict";

    var app = document.getElementById("pgApp");
    if (!app) return;

    var apiUrl = app.getAttribute("data-api-url") || "/passgen/api/generate/";
    var qrApiUrl = app.getAttribute("data-qr-api-url") || "/passgen/api/qr/";
    var projectAuthMinLen = parseInt(app.getAttribute("data-projectauth-min-length") || "12", 10);

    var form = document.getElementById("pgForm");
    var modeInput = document.getElementById("pgModeInput");
    var outputText = document.getElementById("pgOutputText");
    var toggleMaskBtn = document.getElementById("pgToggleMaskBtn");
    var copyBtn = document.getElementById("pgCopyBtn");
    var regenBtn = document.getElementById("pgRegenBtn");
    var batchBtn = document.getElementById("pgBatchBtn");
    var autoClearCheckbox = document.getElementById("pgAutoClear");
    var statusText = document.getElementById("pgStatusText");
    var errorBanner = document.getElementById("pgErrorBanner");

    var meterFill = document.getElementById("pgMeterFill");
    var tierBadge = document.getElementById("pgTierBadge");
    var entropyStat = document.getElementById("pgEntropyStat");
    var crackStat = document.getElementById("pgCrackStat");
    var policyBadge = document.getElementById("pgPolicyBadge");

    var batchPanel = document.getElementById("pgBatchPanel");
    var batchList = document.getElementById("pgBatchList");

    var historyList = document.getElementById("pgHistoryList");
    var historyEmpty = document.getElementById("pgHistoryEmpty");
    var clearHistoryBtn = document.getElementById("pgClearHistoryBtn");

    var auditInput = document.getElementById("pgAuditInput");
    var auditToggleBtn = document.getElementById("pgAuditToggleBtn");
    var auditResult = document.getElementById("pgAuditResult");
    var auditMeterFill = document.getElementById("pgAuditMeterFill");
    var auditTierBadge = document.getElementById("pgAuditTierBadge");
    var auditEntropy = document.getElementById("pgAuditEntropy");
    var auditCrack = document.getElementById("pgAuditCrack");
    var auditChecks = document.getElementById("pgAuditChecks");
    var hibpCheckBtn = document.getElementById("pgHibpCheckBtn");
    var hibpStatus = document.getElementById("pgHibpStatus");

    // QR Transfer
    var qrToggleBtn = document.getElementById("pgQrToggleBtn");
    var qrPanel = document.getElementById("pgQrPanel");
    var qrCloseBtn = document.getElementById("pgQrCloseBtn");
    var qrModeRawBtn = document.getElementById("pgQrModeRawBtn");
    var qrModeWifiBtn = document.getElementById("pgQrModeWifiBtn");
    var wifiFields = document.getElementById("pgWifiFields");
    var wifiSsid = document.getElementById("pgWifiSsid");
    var wifiSecurity = document.getElementById("pgWifiSecurity");
    var wifiHidden = document.getElementById("pgWifiHidden");
    var qrError = document.getElementById("pgQrError");
    var qrGenerateBtn = document.getElementById("pgQrGenerateBtn");
    var qrOutput = document.getElementById("pgQrOutput");
    var qrImage = document.getElementById("pgQrImage");

    // Printable Emergency Recovery Card
    var printCardToggleBtn = document.getElementById("pgPrintCardToggleBtn");
    var recoveryPanel = document.getElementById("pgRecoveryPanel");
    var recoveryCloseBtn = document.getElementById("pgRecoveryCloseBtn");
    var cardLabelInput = document.getElementById("pgCardLabel");
    var cardNotesInput = document.getElementById("pgCardNotes");
    var printBtn = document.getElementById("pgPrintBtn");
    var sheetDate = document.getElementById("pgSheetDate");
    var sheetLabel = document.getElementById("pgSheetLabel");
    var sheetSecrets = document.getElementById("pgSheetSecrets");
    var sheetMeta = document.getElementById("pgSheetMeta");
    var sheetNotesRow = document.getElementById("pgSheetNotesRow");
    var sheetNotes = document.getElementById("pgSheetNotes");

    // Controls
    var lengthRange = document.getElementById("pgLengthRange");
    var lengthValue = document.getElementById("pgLengthValue");
    var upperCb = document.getElementById("pgUpper");
    var lowerCb = document.getElementById("pgLower");
    var numbsCb = document.getElementById("pgNumbs");
    var symbolsCb = document.getElementById("pgSymbols");
    var excludeAmbigCb = document.getElementById("pgExcludeAmbiguous");
    var customSymbolsInput = document.getElementById("pgCustomSymbols");
    var desiredInput = document.getElementById("pgDesired");

    var wordCountRange = document.getElementById("pgWordCountRange");
    var wordCountValue = document.getElementById("pgWordCountValue");
    var separatorSelect = document.getElementById("pgSeparator");
    var capitalizeCb = document.getElementById("pgCapitalize");
    var includeNumberCb = document.getElementById("pgIncludeNumber");

    var syllableRange = document.getElementById("pgSyllableRange");
    var syllableValue = document.getElementById("pgSyllableValue");
    var pronounceSeparatorSelect = document.getElementById("pgPronounceSeparator");
    var pronounceCapCb = document.getElementById("pgPronounceCap");
    var pronounceNumCb = document.getElementById("pgPronounceNum");
    var pronounceSymCb = document.getElementById("pgPronounceSym");

    var pinLengthRange = document.getElementById("pgPinLengthRange");
    var pinLengthValue = document.getElementById("pgPinLengthValue");
    var avoidRepeatingCb = document.getElementById("pgAvoidRepeating");

    var tabs = Array.prototype.slice.call(document.querySelectorAll(".pg-tab"));
    var panels = Array.prototype.slice.call(document.querySelectorAll(".pg-panel"));
    var presetBtns = Array.prototype.slice.call(document.querySelectorAll(".pg-preset-chip[data-preset]"));

    var currentPassword = outputText ? (outputText.getAttribute("data-raw-password") || "") : "";
    var currentBatchPasswords = currentPassword ? [currentPassword] : [];
    var currentAnalysis = null;
    var activeQrMode = "raw";
    var isMasked = false;
    var sessionHistory = [];
    var clipboardTimer = null;
    var clipboardCountdown = null;
    var debounceTimer = null;

    function getCsrfToken() {
        var tokenInput = form ? form.querySelector('input[name="csrfmiddlewaretoken"]') : null;
        if (tokenInput && tokenInput.value) return tokenInput.value;
        var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : "";
    }

    function showError(msg) {
        if (!errorBanner) return;
        if (msg) {
            errorBanner.textContent = msg;
            errorBanner.hidden = false;
        } else {
            errorBanner.textContent = "";
            errorBanner.hidden = true;
        }
    }

    function setStatus(msg) {
        if (statusText) {
            statusText.textContent = msg || "";
        }
    }

    function renderPasswordDisplay(pw) {
        currentPassword = pw || "";
        if (!outputText) return;
        outputText.setAttribute("data-raw-password", currentPassword);
        outputText.innerHTML = "";

        if (!currentPassword) {
            outputText.classList.remove("pg-masked");
            var ph = document.createElement("span");
            ph.className = "pg-output-placeholder";
            ph.textContent = "Click Generate to create a cryptographically secure password.";
            outputText.appendChild(ph);
            return;
        }

        if (isMasked) {
            outputText.classList.add("pg-masked");
            outputText.textContent = "\u2022".repeat(Math.min(currentPassword.length, 32));
            return;
        }

        outputText.classList.remove("pg-masked");
        var frag = document.createDocumentFragment();
        for (var i = 0; i < currentPassword.length; i++) {
            var ch = currentPassword.charAt(i);
            var span = document.createElement("span");
            if (/[0-9]/.test(ch)) {
                span.className = "pg-ch-digit";
            } else if (!/[A-Za-z]/.test(ch)) {
                span.className = "pg-ch-symbol";
            }
            span.textContent = ch;
            frag.appendChild(span);
        }
        outputText.appendChild(frag);
    }

    function updateAnalysisUI(analysis) {
        if (!analysis) return;
        var tier = analysis.tier || "weak";
        var score = typeof analysis.score === "number" ? analysis.score : 0;

        if (meterFill) {
            meterFill.setAttribute("data-tier", tier);
            meterFill.style.width = score + "%";
        }
        if (tierBadge) {
            tierBadge.setAttribute("data-tier", tier);
            tierBadge.textContent = analysis.label || "Weak";
        }
        if (entropyStat) {
            entropyStat.textContent = (analysis.entropy_bits || 0) + " bits";
        }
        if (crackStat) {
            crackStat.textContent = analysis.crack_time || "Instant";
        }
        if (policyBadge) {
            if (analysis.meets_projectauth) {
                policyBadge.classList.add("is-pass");
                policyBadge.innerHTML = '<i class="fa-solid fa-circle-check" aria-hidden="true"></i> ProjectAuth Ready';
            } else {
                policyBadge.classList.remove("is-pass");
                policyBadge.innerHTML = '<i class="fa-regular fa-circle" aria-hidden="true"></i> Below ProjectAuth Policy';
            }
        }
    }

    function addToHistory(pw, mode, analysis) {
        if (!pw) return;
        if (sessionHistory.length && sessionHistory[0].password === pw) return;
        sessionHistory.unshift({
            password: pw,
            mode: mode,
            entropy: analysis ? analysis.entropy_bits : 0,
            label: analysis ? analysis.label : "",
            time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
        });
        if (sessionHistory.length > 10) {
            sessionHistory.pop();
        }
        renderHistory();
    }

    function renderHistory() {
        if (!historyList) return;
        historyList.innerHTML = "";
        if (historyEmpty) {
            historyEmpty.hidden = sessionHistory.length > 0;
        }
        sessionHistory.forEach(function (item) {
            var li = document.createElement("li");
            li.className = "pg-history-item";

            var meta = document.createElement("div");
            meta.className = "pg-history-meta";

            var pwSpan = document.createElement("span");
            pwSpan.className = "pg-history-pw";
            pwSpan.textContent = isMasked ? "\u2022".repeat(Math.min(item.password.length, 16)) : item.password;

            var sub = document.createElement("span");
            sub.className = "pg-history-sub";
            sub.textContent = item.mode.toUpperCase() + " \u2022 " + item.entropy + " bits \u2022 " + item.time;

            meta.appendChild(pwSpan);
            meta.appendChild(sub);

            var copyItemBtn = document.createElement("button");
            copyItemBtn.type = "button";
            copyItemBtn.className = "pg-btn pg-btn-secondary pg-btn-sm";
            copyItemBtn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i> Copy';
            copyItemBtn.addEventListener("click", function () {
                copyText(item.password, "Copied history item");
            });

            li.appendChild(meta);
            li.appendChild(copyItemBtn);
            historyList.appendChild(li);
        });
    }

    function renderBatch(passwords) {
        if (!batchPanel || !batchList) return;
        batchList.innerHTML = "";
        if (!passwords || passwords.length <= 1) {
            batchPanel.hidden = true;
            return;
        }
        batchPanel.hidden = false;
        passwords.forEach(function (pw, idx) {
            var li = document.createElement("li");
            li.className = "pg-batch-item";

            var pwSpan = document.createElement("span");
            pwSpan.className = "pg-batch-pw";
            pwSpan.textContent = pw;

            var btn = document.createElement("button");
            btn.type = "button";
            btn.className = "pg-btn pg-btn-secondary pg-btn-sm";
            btn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i> Copy #' + (idx + 1);
            btn.addEventListener("click", function () {
                copyText(pw, "Copied option #" + (idx + 1));
            });

            li.appendChild(pwSpan);
            li.appendChild(btn);
            batchList.appendChild(li);
        });
    }

    function clearClipboardTimers() {
        if (clipboardTimer) {
            clearTimeout(clipboardTimer);
            clipboardTimer = null;
        }
        if (clipboardCountdown) {
            clearInterval(clipboardCountdown);
            clipboardCountdown = null;
        }
    }

    function fallbackCopy(text) {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        var ok = false;
        try {
            ok = document.execCommand("copy");
        } catch (e) {
            ok = false;
        }
        document.body.removeChild(ta);
        return ok;
    }

    function copyText(text, label) {
        if (!text) return;
        clearClipboardTimers();

        var onCopied = function () {
            if (autoClearCheckbox && autoClearCheckbox.checked) {
                var remaining = 30;
                setStatus((label || "Copied to clipboard") + " \u2022 Clearing in " + remaining + "s");
                clipboardCountdown = setInterval(function () {
                    remaining -= 1;
                    if (remaining > 0) {
                        setStatus((label || "Copied to clipboard") + " \u2022 Clearing in " + remaining + "s");
                    }
                }, 1000);
                clipboardTimer = setTimeout(function () {
                    clearClipboardTimers();
                    if (navigator.clipboard && navigator.clipboard.writeText) {
                        navigator.clipboard.writeText("").catch(function () {});
                    }
                    setStatus("Clipboard cleared for your privacy.");
                }, 30000);
            } else {
                setStatus(label || "Copied to clipboard!");
                clipboardTimer = setTimeout(function () {
                    setStatus("");
                }, 3500);
            }
        };

        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).then(onCopied, function () {
                if (fallbackCopy(text)) onCopied();
            });
        } else if (fallbackCopy(text)) {
            onCopied();
        }
    }

    function collectParams(batchCount) {
        var mode = modeInput ? modeInput.value : "random";
        return {
            mode: mode,
            length: lengthRange ? parseInt(lengthRange.value, 10) : 16,
            upper: upperCb ? upperCb.checked : true,
            lower: lowerCb ? lowerCb.checked : true,
            numbs: numbsCb ? numbsCb.checked : true,
            symbols: symbolsCb ? symbolsCb.checked : true,
            exclude_ambiguous: excludeAmbigCb ? excludeAmbigCb.checked : false,
            custom_symbols: customSymbolsInput ? customSymbolsInput.value : "",
            desired: desiredInput ? desiredInput.value : "",
            word_count: wordCountRange ? parseInt(wordCountRange.value, 10) : 4,
            separator: separatorSelect ? separatorSelect.value : "hyphen",
            capitalize: capitalizeCb ? capitalizeCb.checked : true,
            include_number: includeNumberCb ? includeNumberCb.checked : true,
            syllable_count: syllableRange ? parseInt(syllableRange.value, 10) : 4,
            pronounceable_separator: pronounceSeparatorSelect ? pronounceSeparatorSelect.value : "hyphen",
            pronounceable_capitalize: pronounceCapCb ? pronounceCapCb.checked : true,
            pronounceable_number: pronounceNumCb ? pronounceNumCb.checked : true,
            pronounceable_symbol: pronounceSymCb ? pronounceSymCb.checked : true,
            pin_length: pinLengthRange ? parseInt(pinLengthRange.value, 10) : 6,
            avoid_repeating: avoidRepeatingCb ? avoidRepeatingCb.checked : true,
            batch_count: batchCount || 1
        };
    }

    function requestGeneration(batchCount) {
        var params = collectParams(batchCount || 1);
        if (params.mode === "desired" && !params.desired.trim()) {
            showError("Enter a base word or phrase to fortify.");
            return;
        }
        showError("");

        fetch(apiUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCsrfToken()
            },
            body: JSON.stringify(params)
        })
            .then(function (resp) {
                return resp.json().then(function (data) {
                    return { ok: resp.ok, data: data };
                });
            })
            .then(function (res) {
                if (!res.ok || !res.data.success) {
                    showError(res.data.error || "Could not generate password.");
                    return;
                }
                currentBatchPasswords = (res.data.passwords && res.data.passwords.length)
                    ? res.data.passwords
                    : [res.data.password];
                currentAnalysis = res.data.analysis;
                renderPasswordDisplay(res.data.password);
                updateAnalysisUI(res.data.analysis);
                addToHistory(res.data.password, res.data.mode, res.data.analysis);
                renderBatch(res.data.passwords);
                updateRecoverySheet();
                if (qrPanel && !qrPanel.hidden) {
                    if (activeQrMode === "raw") {
                        requestQrCode();
                    } else {
                        clearQrOutput();
                    }
                }
            })
            .catch(function () {
                showError("Network error while generating password. Please try again.");
            });
    }

    function scheduleGeneration() {
        if (debounceTimer) clearTimeout(debounceTimer);
        debounceTimer = setTimeout(function () {
            requestGeneration(1);
        }, 120);
    }

    function setActiveMode(mode, skipGenerate) {
        if (modeInput) modeInput.value = mode;
        tabs.forEach(function (tab) {
            var isSelected = tab.getAttribute("data-mode") === mode;
            tab.setAttribute("aria-selected", isSelected ? "true" : "false");
        });
        panels.forEach(function (panel) {
            var panelModes = (panel.getAttribute("data-for-modes") || "").split(",");
            panel.hidden = panelModes.indexOf(mode) === -1;
        });
        if (!skipGenerate && (mode !== "desired" || (desiredInput && desiredInput.value.trim()))) {
            requestGeneration(1);
        }
    }

    function clearPresetHighlight() {
        presetBtns.forEach(function (b) {
            b.classList.remove("is-active");
        });
    }

    function applyPreset(name, btnEl) {
        clearPresetHighlight();
        if (btnEl) btnEl.classList.add("is-active");

        if (name === "projectauth") {
            if (lengthRange) { lengthRange.value = "16"; lengthValue.textContent = "16"; }
            if (upperCb) upperCb.checked = true;
            if (lowerCb) lowerCb.checked = true;
            if (numbsCb) numbsCb.checked = true;
            if (symbolsCb) symbolsCb.checked = true;
            if (excludeAmbigCb) excludeAmbigCb.checked = true;
            setActiveMode("random", true);
            requestGeneration(1);
        } else if (name === "ultra") {
            if (lengthRange) { lengthRange.value = "24"; lengthValue.textContent = "24"; }
            if (upperCb) upperCb.checked = true;
            if (lowerCb) lowerCb.checked = true;
            if (numbsCb) numbsCb.checked = true;
            if (symbolsCb) symbolsCb.checked = true;
            if (excludeAmbigCb) excludeAmbigCb.checked = false;
            setActiveMode("random", true);
            requestGeneration(1);
        } else if (name === "passphrase") {
            if (wordCountRange) { wordCountRange.value = "4"; wordCountValue.textContent = "4"; }
            if (separatorSelect) separatorSelect.value = "hyphen";
            if (capitalizeCb) capitalizeCb.checked = true;
            if (includeNumberCb) includeNumberCb.checked = true;
            setActiveMode("passphrase", true);
            requestGeneration(1);
        } else if (name === "pronounceable") {
            if (syllableRange) { syllableRange.value = "4"; syllableValue.textContent = "4"; }
            if (pronounceSeparatorSelect) pronounceSeparatorSelect.value = "hyphen";
            if (pronounceCapCb) pronounceCapCb.checked = true;
            if (pronounceNumCb) pronounceNumCb.checked = true;
            if (pronounceSymCb) pronounceSymCb.checked = true;
            setActiveMode("pronounceable", true);
            requestGeneration(1);
        } else if (name === "readable") {
            if (lengthRange) { lengthRange.value = "14"; lengthValue.textContent = "14"; }
            if (upperCb) upperCb.checked = true;
            if (lowerCb) lowerCb.checked = true;
            if (numbsCb) numbsCb.checked = true;
            if (symbolsCb) symbolsCb.checked = false;
            if (excludeAmbigCb) excludeAmbigCb.checked = true;
            setActiveMode("random", true);
            requestGeneration(1);
        } else if (name === "pin6") {
            if (pinLengthRange) { pinLengthRange.value = "6"; pinLengthValue.textContent = "6"; }
            if (avoidRepeatingCb) avoidRepeatingCb.checked = true;
            setActiveMode("pin", true);
            requestGeneration(1);
        }
    }

    // --- QR Code Transfer ---
    function showQrError(msg) {
        if (!qrError) return;
        if (msg) {
            qrError.textContent = msg;
            qrError.hidden = false;
        } else {
            qrError.textContent = "";
            qrError.hidden = true;
        }
    }

    function clearQrOutput() {
        if (qrImage) qrImage.removeAttribute("src");
        if (qrOutput) qrOutput.hidden = true;
        showQrError("");
    }

    function setQrMode(mode) {
        activeQrMode = mode === "wifi" ? "wifi" : "raw";
        if (qrModeRawBtn) qrModeRawBtn.classList.toggle("is-active", activeQrMode === "raw");
        if (qrModeWifiBtn) qrModeWifiBtn.classList.toggle("is-active", activeQrMode === "wifi");
        if (wifiFields) wifiFields.hidden = activeQrMode !== "wifi";
        clearQrOutput();
    }

    function requestQrCode() {
        var payload = {
            qr_mode: activeQrMode,
            password: currentPassword
        };
        if (activeQrMode === "wifi") {
            payload.ssid = wifiSsid ? wifiSsid.value : "";
            payload.security = wifiSecurity ? wifiSecurity.value : "WPA";
            payload.hidden = wifiHidden ? wifiHidden.checked : false;
        }
        showQrError("");

        fetch(qrApiUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCsrfToken()
            },
            body: JSON.stringify(payload)
        })
            .then(function (resp) {
                return resp.json().then(function (data) {
                    return { ok: resp.ok, data: data };
                });
            })
            .then(function (res) {
                if (!res.ok || !res.data.success || !res.data.data_uri) {
                    clearQrOutput();
                    showQrError(res.data.error || "Could not generate QR code.");
                    return;
                }
                if (qrImage) qrImage.src = res.data.data_uri;
                if (qrOutput) qrOutput.hidden = false;
            })
            .catch(function () {
                clearQrOutput();
                showQrError("Network error while generating QR code.");
            });
    }

    // --- HIBP k-Anonymity Zero-Knowledge Breach Check ---
    function sha1HexUpper(text) {
        if (!window.crypto || !window.crypto.subtle || typeof TextEncoder === "undefined") {
            return Promise.reject(new Error("Web Crypto SubtleCrypto is unavailable in this browser."));
        }
        var data = new TextEncoder().encode(text);
        return window.crypto.subtle.digest("SHA-1", data).then(function (buf) {
            var bytes = new Uint8Array(buf);
            var hex = [];
            for (var i = 0; i < bytes.length; i++) {
                hex.push(("0" + bytes[i].toString(16)).slice(-2));
            }
            return hex.join("").toUpperCase();
        });
    }

    function setHibpStatus(cls, text) {
        if (!hibpStatus) return;
        hibpStatus.className = "pg-hibp-status" + (cls ? " " + cls : "");
        hibpStatus.textContent = text || "";
        hibpStatus.hidden = !text;
    }

    function checkHibpBreach() {
        var pw = auditInput ? auditInput.value : "";
        if (!pw) {
            setHibpStatus("is-error", "Enter a password above first.");
            return;
        }
        setHibpStatus("", "Computing SHA-1 locally and querying k-Anonymity range...");
        sha1HexUpper(pw)
            .then(function (hash) {
                var prefix = hash.slice(0, 5);
                var suffix = hash.slice(5);
                return fetch("https://api.pwnedpasswords.com/range/" + prefix, {
                    headers: { "Add-Padding": "true" }
                }).then(function (resp) {
                    if (!resp.ok) {
                        throw new Error("HIBP API returned HTTP " + resp.status);
                    }
                    return resp.text().then(function (body) {
                        return { body: body, suffix: suffix };
                    });
                });
            })
            .then(function (res) {
                var lines = res.body.split(/\r?\n/);
                var matchCount = 0;
                for (var i = 0; i < lines.length; i++) {
                    var parts = lines[i].split(":");
                    if (parts.length === 2 && parts[0].trim().toUpperCase() === res.suffix) {
                        var count = parseInt(parts[1].trim(), 10);
                        if (count > 0) {
                            matchCount = count;
                        }
                        break;
                    }
                }
                if (matchCount > 0) {
                    setHibpStatus(
                        "is-pwned",
                        "Found in " + matchCount.toLocaleString() + " known data breach(es). Do not use this password."
                    );
                } else {
                    setHibpStatus(
                        "is-safe",
                        "0 matches found in Have I Been Pwned breach corpus."
                    );
                }
            })
            .catch(function () {
                setHibpStatus(
                    "is-error",
                    "Could not reach HIBP range service (offline or blocked). Local strength metrics above remain active."
                );
            });
    }

    // --- Printable Emergency Recovery Card ---
    function updateRecoverySheet() {
        if (!recoveryPanel) return;
        if (sheetDate) {
            sheetDate.textContent = new Date().toLocaleDateString([], {
                year: "numeric",
                month: "short",
                day: "numeric"
            });
        }
        if (sheetLabel) {
            var labelVal = cardLabelInput ? cardLabelInput.value.trim() : "";
            sheetLabel.textContent = labelVal || "Personal Vault Credential";
        }
        if (sheetNotes && sheetNotesRow) {
            var noteVal = cardNotesInput ? cardNotesInput.value.trim() : "";
            sheetNotes.textContent = noteVal;
            sheetNotesRow.hidden = !noteVal;
        }
        if (sheetSecrets) {
            sheetSecrets.innerHTML = "";
            var items = (currentBatchPasswords && currentBatchPasswords.length)
                ? currentBatchPasswords
                : (currentPassword ? [currentPassword] : []);
            if (!items.length) {
                sheetSecrets.textContent = "(Generate a password or batch first)";
            } else if (items.length === 1) {
                sheetSecrets.textContent = items[0];
            } else {
                items.forEach(function (sec, idx) {
                    var row = document.createElement("div");
                    row.className = "pg-print-secret-item";
                    row.textContent = (idx + 1) + ". " + sec;
                    sheetSecrets.appendChild(row);
                });
            }
        }
        if (sheetMeta) {
            var activeMode = modeInput ? modeInput.value.toUpperCase() : "RANDOM";
            var bits = currentAnalysis ? currentAnalysis.entropy_bits : 0;
            var len = currentPassword ? currentPassword.length : 0;
            sheetMeta.textContent = activeMode + " \u2022 " + len + " chars \u2022 " + bits + " bits entropy";
        }
    }

    // --- Local Zero-Network Strength Auditor ---
    function formatCrackTimeLocal(seconds) {
        if (seconds < 1) return "Instant";
        if (seconds < 60) return Math.round(seconds) + " seconds";
        var minutes = seconds / 60;
        if (minutes < 60) return Math.round(minutes) + " minutes";
        var hours = minutes / 60;
        if (hours < 24) return Math.round(hours) + " hours";
        var days = hours / 24;
        if (days < 365) return Math.round(days) + " days";
        var years = days / 365.25;
        if (years < 1000) return Math.round(years) + " years";
        if (years < 1e6) return (years / 1e3).toFixed(1) + "k years";
        if (years < 1e9) return (years / 1e6).toFixed(1) + "M years";
        if (years < 1e12) return (years / 1e9).toFixed(1) + "B years";
        return "Centuries+";
    }

    function runLocalAudit(pw) {
        if (!auditResult) return;
        if (!pw) {
            auditResult.hidden = true;
            return;
        }
        auditResult.hidden = false;

        var hasLower = /[a-z]/.test(pw);
        var hasUpper = /[A-Z]/.test(pw);
        var hasDigit = /[0-9]/.test(pw);
        var hasSymbol = /[^A-Za-z0-9]/.test(pw);

        var pool = 0;
        if (hasLower) pool += 26;
        if (hasUpper) pool += 26;
        if (hasDigit) pool += 10;
        if (hasSymbol) pool += 32;
        if (pool === 0) pool = 10;

        var entropy = Math.round(pw.length * Math.log2(pool) * 10) / 10;
        var seconds = Math.pow(2, Math.min(entropy, 128)) / 2e10;
        var crack = formatCrackTimeLocal(seconds);

        var tier = "weak";
        var label = "Weak";
        if (entropy >= 100) { tier = "unbreakable"; label = "Unbreakable"; }
        else if (entropy >= 80) { tier = "strong"; label = "Strong"; }
        else if (entropy >= 60) { tier = "good"; label = "Good"; }
        else if (entropy >= 40) { tier = "fair"; label = "Fair"; }

        var score = Math.min(100, Math.round((entropy / 110) * 100));
        if (auditMeterFill) {
            auditMeterFill.setAttribute("data-tier", tier);
            auditMeterFill.style.width = score + "%";
        }
        if (auditTierBadge) {
            auditTierBadge.setAttribute("data-tier", tier);
            auditTierBadge.textContent = label;
        }
        if (auditEntropy) auditEntropy.textContent = entropy + " bits";
        if (auditCrack) auditCrack.textContent = crack;

        if (auditChecks) {
            var checks = [
                { ok: pw.length >= projectAuthMinLen, text: "At least " + projectAuthMinLen + " chars (ProjectAuth)" },
                { ok: hasUpper && hasLower, text: "Mixed upper & lowercase" },
                { ok: hasDigit, text: "Contains numbers" },
                { ok: hasSymbol, text: "Contains special symbols" },
                { ok: !/^\d+$/.test(pw), text: "Not entirely numeric" },
                { ok: !/(.)\1{2,}/.test(pw), text: "No 3+ repeated characters" }
            ];
            auditChecks.innerHTML = "";
            checks.forEach(function (c) {
                var li = document.createElement("li");
                li.innerHTML = c.ok
                    ? '<i class="fa-solid fa-check pg-check-ok" aria-hidden="true"></i> ' + c.text
                    : '<i class="fa-solid fa-triangle-exclamation pg-check-warn" aria-hidden="true"></i> ' + c.text;
                auditChecks.appendChild(li);
            });
        }
    }

    // --- Wire Event Listeners ---
    if (form) {
        form.addEventListener("submit", function (e) {
            e.preventDefault();
            requestGeneration(1);
        });
    }

    tabs.forEach(function (tab) {
        tab.addEventListener("click", function () {
            clearPresetHighlight();
            setActiveMode(tab.getAttribute("data-mode"), false);
        });
    });

    presetBtns.forEach(function (btn) {
        btn.addEventListener("click", function () {
            applyPreset(btn.getAttribute("data-preset"), btn);
        });
    });

    function bindRangeWithSteppers(rangeEl, valueEl, decId, incId) {
        if (!rangeEl || !valueEl) return;
        var sync = function () {
            valueEl.textContent = rangeEl.value;
            clearPresetHighlight();
            scheduleGeneration();
        };
        rangeEl.addEventListener("input", sync);

        var decBtn = document.getElementById(decId);
        var incBtn = document.getElementById(incId);
        if (decBtn) {
            decBtn.addEventListener("click", function () {
                var min = parseInt(rangeEl.min, 10);
                var val = parseInt(rangeEl.value, 10);
                if (val > min) {
                    rangeEl.value = String(val - 1);
                    sync();
                }
            });
        }
        if (incBtn) {
            incBtn.addEventListener("click", function () {
                var max = parseInt(rangeEl.max, 10);
                var val = parseInt(rangeEl.value, 10);
                if (val < max) {
                    rangeEl.value = String(val + 1);
                    sync();
                }
            });
        }
    }

    bindRangeWithSteppers(lengthRange, lengthValue, "pgLengthDec", "pgLengthInc");
    bindRangeWithSteppers(wordCountRange, wordCountValue, "pgWordsDec", "pgWordsInc");
    bindRangeWithSteppers(syllableRange, syllableValue, "pgSyllablesDec", "pgSyllablesInc");
    bindRangeWithSteppers(pinLengthRange, pinLengthValue, "pgPinDec", "pgPinInc");

    [
        upperCb, lowerCb, numbsCb, symbolsCb, excludeAmbigCb,
        capitalizeCb, includeNumberCb,
        pronounceCapCb, pronounceNumCb, pronounceSymCb,
        avoidRepeatingCb
    ].forEach(function (cb) {
        if (!cb) return;
        cb.addEventListener("change", function () {
            clearPresetHighlight();
            scheduleGeneration();
        });
    });

    if (separatorSelect) {
        separatorSelect.addEventListener("change", function () {
            clearPresetHighlight();
            scheduleGeneration();
        });
    }

    if (pronounceSeparatorSelect) {
        pronounceSeparatorSelect.addEventListener("change", function () {
            clearPresetHighlight();
            scheduleGeneration();
        });
    }

    if (customSymbolsInput) {
        customSymbolsInput.addEventListener("input", function () {
            clearPresetHighlight();
            scheduleGeneration();
        });
    }

    if (desiredInput) {
        desiredInput.addEventListener("input", function () {
            if (desiredInput.value.trim()) {
                scheduleGeneration();
            }
        });
    }

    if (regenBtn) {
        regenBtn.addEventListener("click", function () {
            requestGeneration(1);
        });
    }

    if (batchBtn) {
        batchBtn.addEventListener("click", function () {
            requestGeneration(5);
        });
    }

    if (copyBtn) {
        copyBtn.addEventListener("click", function () {
            copyText(currentPassword, "Password copied");
        });
    }

    if (toggleMaskBtn) {
        toggleMaskBtn.addEventListener("click", function () {
            isMasked = !isMasked;
            toggleMaskBtn.setAttribute("aria-pressed", isMasked ? "true" : "false");
            toggleMaskBtn.setAttribute("aria-label", isMasked ? "Show password" : "Hide password");
            toggleMaskBtn.innerHTML = isMasked
                ? '<i class="fa-regular fa-eye" aria-hidden="true"></i>'
                : '<i class="fa-regular fa-eye-slash" aria-hidden="true"></i>';
            renderPasswordDisplay(currentPassword);
            renderHistory();
        });
    }

    if (clearHistoryBtn) {
        clearHistoryBtn.addEventListener("click", function () {
            sessionHistory = [];
            renderHistory();
        });
    }

    if (auditInput) {
        auditInput.addEventListener("input", function () {
            setHibpStatus("", "");
            runLocalAudit(auditInput.value);
        });
    }

    if (hibpCheckBtn) {
        hibpCheckBtn.addEventListener("click", checkHibpBreach);
    }

    if (qrToggleBtn && qrPanel) {
        qrToggleBtn.addEventListener("click", function () {
            var opening = qrPanel.hidden;
            qrPanel.hidden = !opening;
            qrToggleBtn.setAttribute("aria-expanded", opening ? "true" : "false");
            if (opening && activeQrMode === "raw" && currentPassword) {
                requestQrCode();
            } else if (!opening) {
                clearQrOutput();
            }
        });
    }

    if (qrCloseBtn && qrPanel) {
        qrCloseBtn.addEventListener("click", function () {
            clearQrOutput();
            qrPanel.hidden = true;
            if (qrToggleBtn) qrToggleBtn.setAttribute("aria-expanded", "false");
        });
    }

    if (qrModeRawBtn) {
        qrModeRawBtn.addEventListener("click", function () {
            setQrMode("raw");
            if (currentPassword) requestQrCode();
        });
    }

    if (qrModeWifiBtn) {
        qrModeWifiBtn.addEventListener("click", function () {
            setQrMode("wifi");
        });
    }

    if (qrGenerateBtn) {
        qrGenerateBtn.addEventListener("click", requestQrCode);
    }

    if (printCardToggleBtn && recoveryPanel) {
        printCardToggleBtn.addEventListener("click", function () {
            var opening = recoveryPanel.hidden;
            recoveryPanel.hidden = !opening;
            printCardToggleBtn.setAttribute("aria-expanded", opening ? "true" : "false");
            if (opening) {
                updateRecoverySheet();
                recoveryPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
            }
        });
    }

    if (recoveryCloseBtn && recoveryPanel) {
        recoveryCloseBtn.addEventListener("click", function () {
            recoveryPanel.hidden = true;
            if (printCardToggleBtn) printCardToggleBtn.setAttribute("aria-expanded", "false");
        });
    }

    if (cardLabelInput) {
        cardLabelInput.addEventListener("input", updateRecoverySheet);
    }

    if (cardNotesInput) {
        cardNotesInput.addEventListener("input", updateRecoverySheet);
    }

    if (printBtn) {
        printBtn.addEventListener("click", function () {
            updateRecoverySheet();
            window.print();
        });
    }

    if (auditToggleBtn && auditInput) {
        auditToggleBtn.addEventListener("click", function () {
            var isHidden = auditInput.type === "password";
            auditInput.type = isHidden ? "text" : "password";
            auditToggleBtn.innerHTML = isHidden
                ? '<i class="fa-regular fa-eye-slash" aria-hidden="true"></i>'
                : '<i class="fa-regular fa-eye" aria-hidden="true"></i>';
            auditToggleBtn.setAttribute("aria-label", isHidden ? "Hide audited password" : "Show audited password");
        });
    }

    // Keyboard shortcuts (R = regenerate, C = copy) when not typing
    document.addEventListener("keydown", function (e) {
        if (e.ctrlKey || e.metaKey || e.altKey) return;
        var tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : "";
        if (tag === "input" || tag === "textarea" || tag === "select") return;
        if (e.key === "r" || e.key === "R") {
            e.preventDefault();
            requestGeneration(1);
        } else if (e.key === "c" || e.key === "C") {
            e.preventDefault();
            copyText(currentPassword, "Password copied");
        }
    });

    // Initial render
    setActiveMode(modeInput ? modeInput.value : "random", true);
    if (currentPassword) {
        renderPasswordDisplay(currentPassword);
        updateRecoverySheet();
    } else {
        // Generate an instant strong 16-char password on first load for zero-friction UX
        if (lengthRange && lengthRange.value === "12") {
            lengthRange.value = "16";
            if (lengthValue) lengthValue.textContent = "16";
        }
        requestGeneration(1);
    }
})();
