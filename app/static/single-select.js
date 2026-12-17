'use strict';
(() => {
    let activeSelect = null;
    let nextId = 0;
    const instances = new Set();
    const canonicalLabels = new Map([['yes', 'Yes'], ['no', 'No'], ['na', 'NA']]);

    function optionRecords(select) {
        const seen = new Set();
        return [...select.options].filter(option => {
            if (option.value === '') return false;
            const key = option.value.trim().toLowerCase();
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
        }).map(option => ({
            key: option.value.trim().toLowerCase(),
            value: option.value,
            label: canonicalLabels.get(option.value.trim().toLowerCase()) || option.textContent.trim()
        }));
    }

    function initSingleSelect(select) {
        if (!(select instanceof HTMLSelectElement) || select.multiple) return null;
        if (select.dataset.singleSelectInitialized === 'true') {
            if (select.singleSelect) select.singleSelect.refresh();
            return select.singleSelect || null;
        }
        if (select.singleSelect) {
            select.singleSelect.refresh();
            return select.singleSelect;
        }

        const wrapper = document.createElement('div');
        wrapper.className = 'single-select';
        select.parentNode.insertBefore(wrapper, select);
        wrapper.appendChild(select);
        select.dataset.singleSelectInitialized = 'true';
        select.classList.add('single-select-source');

        const trigger = document.createElement('button');
        trigger.type = 'button';
        trigger.className = 'single-select-trigger';
        trigger.setAttribute('role', 'combobox');
        trigger.setAttribute('aria-haspopup', 'listbox');
        trigger.setAttribute('aria-expanded', 'false');
        trigger.setAttribute('aria-controls', `single-select-list-${++nextId}`);
        const label = select.labels && select.labels[0];
        if (label) {
            if (!label.id) label.id = `single-select-label-${nextId}`;
            trigger.setAttribute('aria-labelledby', label.id);
        }

        const value = document.createElement('span');
        value.className = 'single-select-value';
        const chevron = document.createElement('span');
        chevron.className = 'single-select-chevron';
        chevron.setAttribute('aria-hidden', 'true');
        trigger.append(value, chevron);

        const panel = document.createElement('div');
        panel.className = 'single-select-panel';
        panel.id = trigger.getAttribute('aria-controls');
        panel.setAttribute('role', 'listbox');
        if (label) panel.setAttribute('aria-labelledby', label.id);
        panel.hidden = true;
        document.body.appendChild(panel);

        const error = document.createElement('span');
        error.className = 'single-select-error';
        error.id = `single-select-error-${nextId}`;
        error.setAttribute('role', 'alert');
        error.hidden = true;
        trigger.setAttribute('aria-describedby', error.id);
        wrapper.append(trigger, error);

        let records = [];
        let activeIndex = -1;

        function setInvalid(invalid) {
            trigger.setAttribute('aria-invalid', String(Boolean(invalid)));
            error.hidden = !invalid;
            error.textContent = invalid ? (select.validationMessage || 'Choose an option.') : '';
        }

        function refresh() {
            records = optionRecords(select);
            const selected = select.value.trim().toLowerCase();
            const selectedRecord = records.find(record => record.key === selected);
            const placeholder = [...select.options].find(option => option.value === '')?.textContent.trim() || '';
            value.textContent = selectedRecord ? selectedRecord.label : placeholder;
            trigger.classList.toggle('is-placeholder', !selectedRecord);
            trigger.disabled = select.disabled;
            trigger.setAttribute('aria-disabled', String(select.disabled));
            trigger.setAttribute('aria-required', String(select.required));
            const selectedKey = selectedRecord?.key;
            panel.replaceChildren();
            records.forEach((record, index) => {
                const item = document.createElement('div');
                item.className = 'single-select-option';
                item.id = `${panel.id}-option-${index}`;
                item.setAttribute('role', 'option');
                item.setAttribute('aria-selected', String(record.key === selectedKey));
                item.dataset.optionIndex = String(index);
                item.textContent = record.label;
                panel.appendChild(item);
            });
            if (activeIndex >= records.length) activeIndex = records.length - 1;
            if (select.disabled && activeSelect === instance) close();
        }

        function positionPanel() {
            if (panel.hidden) return;
            const rect = trigger.getBoundingClientRect();
            panel.style.left = `${rect.left}px`;
            panel.style.top = `${rect.bottom}px`;
            panel.style.width = `${rect.width}px`;
            panel.style.maxWidth = `${rect.width}px`;
            panel.style.maxHeight = `${Math.max(60, Math.min(240, window.innerHeight - rect.bottom - 8))}px`;
        }

        function setActive(index) {
            if (!records.length) {
                activeIndex = -1;
                trigger.removeAttribute('aria-activedescendant');
                return;
            }
            activeIndex = Math.max(0, Math.min(index, records.length - 1));
            trigger.setAttribute('aria-activedescendant', `${panel.id}-option-${activeIndex}`);
            panel.querySelectorAll('[role="option"]').forEach((item, i) => {
                item.classList.toggle('is-active', i === activeIndex);
            });
            panel.children[activeIndex]?.scrollIntoView({ block: 'nearest' });
        }

        function open() {
            if (select.disabled || activeSelect === instance) return;
            if (activeSelect) activeSelect.close();
            refresh();
            activeSelect = instance;
            panel.hidden = false;
            trigger.setAttribute('aria-expanded', 'true');
            const selected = records.findIndex(record => record.key === select.value.trim().toLowerCase());
            setActive(selected < 0 ? 0 : selected);
            positionPanel();
        }

        function close() {
            panel.hidden = true;
            trigger.setAttribute('aria-expanded', 'false');
            trigger.removeAttribute('aria-activedescendant');
            if (activeSelect === instance) activeSelect = null;
        }

        function choose(index) {
            const record = records[index];
            if (!record || select.disabled) return;
            select.value = record.value;
            select.dispatchEvent(new Event('change', { bubbles: true }));
            setInvalid(false);
            refresh();
            close();
            trigger.focus();
        }

        const observer = new MutationObserver(refresh);
        const instance = {
            close,
            destroy() {
                close();
                observer.disconnect();
                panel.remove();
                select.classList.remove('single-select-source');
                delete select.dataset.singleSelectInitialized;
                delete select.singleSelect;
            },
            panel,
            positionPanel,
            refresh,
            focus: () => trigger.focus(),
            setInvalid,
            trigger,
            wrapper
        };
        select.singleSelect = instance;
        instances.add(instance);
        trigger.addEventListener('click', () => {
            if (activeSelect === instance) close();
            else open();
        });
        trigger.addEventListener('keydown', event => {
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                if (activeSelect !== instance) open();
                else setActive(activeIndex + (event.key === 'ArrowDown' ? 1 : -1));
            } else if (event.key === 'Home' || event.key === 'End') {
                event.preventDefault();
                if (activeSelect !== instance) open();
                setActive(event.key === 'Home' ? 0 : records.length - 1);
            } else if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                if (activeSelect !== instance) open();
                else choose(activeIndex);
            } else if (event.key === 'Escape' && activeSelect === instance) {
                event.preventDefault();
                close();
            } else if (event.key === 'Tab') {
                close();
            }
        });
        panel.addEventListener('click', event => {
            const option = event.target.closest('[role="option"]');
            if (option) choose(Number(option.dataset.optionIndex));
        });
        select.addEventListener('change', () => {
            refresh();
            setInvalid(false);
        });

        observer.observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled'] });
        refresh();
        return instance;
    }

    const detachedSelectObserver = new MutationObserver(() => {
        for (const instance of instances) {
            if (!instance.wrapper.isConnected) {
                instance.destroy();
                instances.delete(instance);
            }
        }
    });
    detachedSelectObserver.observe(document.body, { childList: true, subtree: true });

    document.addEventListener('pointerdown', event => {
        if (!activeSelect) return;
        if (!activeSelect.wrapper.contains(event.target) && !activeSelect.panel.contains(event.target)) activeSelect.close();
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && activeSelect) {
            activeSelect.close();
        }
    });
    window.addEventListener('resize', () => activeSelect?.positionPanel?.());
    document.addEventListener('scroll', () => activeSelect?.positionPanel?.(), true);

    window.initSingleSelect = initSingleSelect;
})();
