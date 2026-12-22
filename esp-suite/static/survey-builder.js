'use strict';
// Survey builder: section cards with insert points, a settings side panel, reordering and validation.
(() => {
  const formEl = document.getElementById('survey-builder');
  const field = document.getElementById('survey-questions');
  const list = document.getElementById('question-list');
  const count = document.getElementById('question-count');
  if (!formEl || !field || !list) return;
  const catalogue = JSON.parse(document.getElementById('survey-catalogue').value);
  const TYPES = catalogue.types;
  const DESCRIPTIONS = catalogue.descriptions;
  const RANGES = catalogue.ranges;
  const OPTION_TYPES = ['choice', 'checkbox', 'dropdown'];
  const GLYPHS = {choice: '◉', checkbox: '☑', range: '▭', dropdown: '▾', open: '✎', email: '@', content: '¶'};
  const MAX_SECTIONS = 30;
  const MAX_OPTIONS = 12;
  let sections;
  try { sections = JSON.parse(field.value); } catch { sections = []; }
  if (!Array.isArray(sections)) sections = [];
  let pickerAt = -1;
  let showErrors = false;
  let focusTarget = null;

  const el = (tag, attrs = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
      else if (value === true) node.setAttribute(key, '');
      else if (value !== false && value !== undefined) node.setAttribute(key, value);
    }
    for (const child of children) if (child) node.append(child);
    return node;
  };

  const blank = (type) => {
    if (type === 'content') return {type, text: ''};
    const section = {type, text: '', required: false};
    if (OPTION_TYPES.includes(type)) section.options = ['', ''];
    if (type === 'choice' || type === 'checkbox') section.other = false;
    if (type === 'range') Object.assign(section, {values: '0-10', low: '', high: ''});
    return section;
  };

  const convert = (section, type) => {
    const next = blank(type);
    if (type !== 'content' && section.type !== 'content') {
      next.text = section.text;
      next.required = !!section.required;
    } else if (type === 'content' && section.type === 'content') next.text = section.text;
    if (next.options && section.options) next.options = section.options.slice();
    return next;
  };

  const sync = () => {
    field.value = JSON.stringify(sections);
    const asked = sections.filter((s) => s.type !== 'content').length;
    if (count) count.textContent = `${asked} ${asked === 1 ? 'question' : 'questions'} · ${sections.length} ${sections.length === 1 ? 'section' : 'sections'}`;
  };

  const problems = (section) => {
    const found = {};
    if (section.type === 'content') {
      if (!section.text.trim()) found.text = 'The text content is empty';
      return found;
    }
    if (!section.text.trim()) found.text = 'The question title is empty';
    if (section.options) {
      const filled = section.options.map((o) => o.trim()).filter(Boolean);
      if (filled.length < 2) found.options = 'Add at least two options';
      else if (new Set(filled.map((o) => o.toLowerCase())).size !== filled.length) found.options = 'Options must be different';
    }
    return found;
  };

  const picker = (index) => el('div', {class: 'section-picker', role: 'menu', 'aria-label': 'Choose a section type'},
    ...Object.keys(TYPES).map((type) => el('button', {type: 'button', class: 'picker-item', role: 'menuitem',
      onclick: () => { sections.splice(index, 0, blank(type)); pickerAt = -1; focusTarget = `[data-index="${index}"] .section-title`; render(); }},
      el('span', {class: `picker-glyph glyph-${type}`, 'aria-hidden': 'true', text: GLYPHS[type]}),
      el('span', {class: 'picker-text'}, el('strong', {text: TYPES[type]}), el('span', {text: DESCRIPTIONS[type]})))));

  const insertPoint = (index) => {
    const open = pickerAt === index;
    const wrap = el('div', {class: 'insert-point' + (open ? ' open' : '')},
      el('button', {type: 'button', class: 'insert-button', 'aria-expanded': open ? 'true' : 'false',
        'aria-label': open ? 'Close section menu' : `Add a section here (position ${index + 1})`,
        disabled: sections.length >= MAX_SECTIONS && !open,
        onclick: () => { pickerAt = open ? -1 : index; focusTarget = open ? null : '.section-picker .picker-item'; render(); }},
      el('span', {'aria-hidden': 'true', text: open ? '×' : '+'})));
    return open ? el('div', {class: 'insert-group'}, wrap, picker(index)) : wrap;
  };

  const toggle = (label, checked, onchange) => el('label', {class: 'switch'},
    el('span', {text: label}),
    el('input', {type: 'checkbox', role: 'switch', checked, onchange: (event) => onchange(event.target.checked)}),
    el('span', {class: 'switch-track', 'aria-hidden': 'true'}));

  const optionsEditor = (section, index, errors) => {
    const rows = section.options.map((option, position) => {
      const input = el('input', {class: 'option-input', value: option, maxlength: '100', placeholder: `Option ${position + 1}`,
        'aria-label': `Option ${position + 1}`,
        oninput: (event) => { section.options[position] = event.target.value; sync(); },
        onkeydown: (event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            if (section.options.length < MAX_OPTIONS) {
              section.options.splice(position + 1, 0, '');
              focusTarget = {index, option: position + 1};
              render();
            }
          } else if (event.key === 'Backspace' && !event.target.value && section.options.length > 2) {
            event.preventDefault();
            section.options.splice(position, 1);
            focusTarget = {index, option: Math.max(0, position - 1)};
            render();
          }
        }});
      return el('div', {class: 'option-row'},
        el('span', {class: `option-mark mark-${section.type}`, 'aria-hidden': 'true'}),
        input,
        el('button', {type: 'button', class: 'icon-button', 'aria-label': `Remove option ${position + 1}`,
          disabled: section.options.length <= 2,
          onclick: () => { section.options.splice(position, 1); render(); }, text: '−'}),
        el('button', {type: 'button', class: 'icon-button', 'aria-label': `Add an option after option ${position + 1}`,
          disabled: section.options.length >= MAX_OPTIONS,
          onclick: () => { section.options.splice(position + 1, 0, ''); focusTarget = {index, option: position + 1}; render(); }, text: '+'}));
    });
    const other = section.other ? el('div', {class: 'option-row option-other'},
      el('span', {class: `option-mark mark-${section.type}`, 'aria-hidden': 'true'}),
      el('span', {class: 'preview-field', text: 'Other: respondents type their own answer'})) : null;
    return el('div', {class: 'options-editor'}, ...rows, other,
      errors.options ? el('p', {class: 'field-error', text: errors.options}) : null,
      el('p', {class: 'builder-tip', text: 'Tip: press Enter to add an option, or Backspace in an empty option to remove it.'}));
  };

  const rangePreview = (section) => {
    const [low, high] = section.values.split('-').map(Number);
    const pills = [];
    for (let score = low; score <= high; score += 1) pills.push(el('span', {class: 'range-pill', text: String(score)}));
    return el('div', {class: 'range-editor'},
      el('div', {class: 'range-pills', 'aria-hidden': 'true'}, ...pills),
      el('div', {class: 'range-labels'},
        el('input', {value: section.low || '', maxlength: '40', placeholder: 'Set low range label', 'aria-label': 'Low range label',
          oninput: (event) => { section.low = event.target.value; sync(); }}),
        el('input', {value: section.high || '', maxlength: '40', placeholder: 'Set high range label', 'aria-label': 'High range label',
          oninput: (event) => { section.high = event.target.value; sync(); }})));
  };

  const card = (section, index) => {
    const errors = showErrors ? problems(section) : {};
    const main = el('div', {class: 'section-main'});
    if (section.type === 'content') {
      main.append(el('label', {class: 'section-label'}, el('span', {text: 'Text content'}),
        el('textarea', {class: 'section-title', rows: '3', maxlength: '1000', placeholder: 'Add a text block between questions…',
          oninput: (event) => { section.text = event.target.value; sync(); }}, document.createTextNode(section.text))));
    } else {
      const head = el('div', {class: 'section-label-row'},
        el('label', {class: 'section-label', for: `section-${index}`, text: 'What would you like to ask?'}),
        errors.text ? el('span', {class: 'field-error', text: errors.text}) : null);
      main.append(head, el('input', {id: `section-${index}`, class: 'section-title' + (errors.text ? ' invalid' : ''), value: section.text,
        maxlength: '200', placeholder: 'Your question text goes here…',
        oninput: (event) => { section.text = event.target.value; sync(); }}));
      if (section.options) main.append(optionsEditor(section, index, errors));
      else if (section.type === 'range') main.append(rangePreview(section));
      else main.append(el('div', {class: 'preview-field', text: section.type === 'email' ? 'youremail@example.com' : 'Answer goes here…'}));
    }
    if (section.type === 'content' && errors.text) main.append(el('p', {class: 'field-error', text: errors.text}));

    const typeSelect = el('select', {'aria-label': 'Section type',
      onchange: (event) => { sections[index] = convert(section, event.target.value); render(); }},
      ...Object.keys(TYPES).map((type) => el('option', {value: type, selected: type === section.type, text: TYPES[type]})));
    const panel = el('aside', {class: 'section-panel', 'aria-label': `Settings for section ${index + 1}`},
      el('label', {class: 'panel-field'}, el('span', {text: 'Section type'}), typeSelect));
    if (section.type === 'range') {
      panel.append(el('label', {class: 'panel-field'}, el('span', {text: 'Values'}),
        el('select', {onchange: (event) => { section.values = event.target.value; render(); }},
          ...RANGES.map((value) => el('option', {value, selected: value === section.values, text: value.replace('-', ' – ')})))));
    }
    if (section.type !== 'content') {
      panel.append(toggle('Required', !!section.required, (value) => { section.required = value; sync(); }));
    }
    if (section.type === 'choice' || section.type === 'checkbox') {
      panel.append(toggle('Toggle "Other" option', !!section.other, (value) => { section.other = value; render(); }));
    }
    panel.append(el('div', {class: 'panel-actions'},
      el('button', {type: 'button', class: 'panel-link', disabled: sections.length >= MAX_SECTIONS,
        onclick: () => { sections.splice(index + 1, 0, JSON.parse(JSON.stringify(section))); render(); }, text: 'Duplicate question'}),
      el('button', {type: 'button', class: 'panel-link danger-link', disabled: sections.length <= 1,
        onclick: () => { sections.splice(index, 1); render(); }, text: 'Delete question'})));

    const mover = el('div', {class: 'section-move'},
      el('button', {type: 'button', class: 'icon-button', 'aria-label': `Move section ${index + 1} up`, disabled: index === 0,
        onclick: () => { [sections[index - 1], sections[index]] = [sections[index], sections[index - 1]]; render(); }, text: '▲'}),
      el('span', {class: 'section-index', text: String(index + 1)}),
      el('button', {type: 'button', class: 'icon-button', 'aria-label': `Move section ${index + 1} down`, disabled: index === sections.length - 1,
        onclick: () => { [sections[index + 1], sections[index]] = [sections[index], sections[index + 1]]; render(); }, text: '▼'}));
    return el('div', {class: 'section-card' + (Object.keys(errors).length ? ' has-error' : ''), 'data-index': String(index)},
      mover, el('div', {class: 'section-body'}, main), panel);
  };

  function render() {
    list.replaceChildren();
    sections.forEach((section, index) => { list.append(insertPoint(index), card(section, index)); });
    list.append(insertPoint(sections.length));
    sync();
    if (focusTarget) {
      let target = null;
      if (typeof focusTarget === 'object') {
        target = list.querySelectorAll(`[data-index="${focusTarget.index}"] .option-input`)[focusTarget.option];
      } else target = list.querySelector(focusTarget);
      if (target) target.focus();
      focusTarget = null;
    }
  }

  formEl.addEventListener('submit', (event) => {
    sync();
    const invalid = sections.findIndex((section) => Object.keys(problems(section)).length);
    const asked = sections.some((section) => section.type !== 'content');
    if (invalid >= 0 || !asked) {
      event.preventDefault();
      showErrors = true;
      render();
      if (count) count.textContent = asked ? 'Fix the highlighted sections before saving.' : 'Add at least one question.';
      const bad = list.querySelector('.has-error .section-title') || list.querySelector('.insert-button');
      if (bad) bad.focus();
    }
  });
  render();
})();
