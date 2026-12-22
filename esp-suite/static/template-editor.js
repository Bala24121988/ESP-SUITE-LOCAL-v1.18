'use strict';

const editor = document.querySelector('#email-editor');
if (editor) {
  const navigation = document.querySelector('#editor-nav-toggle');
  navigation?.addEventListener('click', () => {
    const compact = document.body.classList.toggle('navigation-compact');
    navigation.setAttribute('aria-expanded', String(!compact));
    navigation.setAttribute('aria-label', compact ? 'Expand main menu' : 'Collapse main menu');
    navigation.querySelector('.editor-menu-label').textContent = compact ? 'Menu' : 'Collapse menu';
  });
  const state = editor.querySelector('#editor-state');
  const canvas = editor.querySelector('#editor-blocks');
  const dropEnd = editor.querySelector('#editor-drop-end');
  const emptyDesign = editor.querySelector('#editor-empty');
  const dropLabel = editor.querySelector('#editor-drop-label');
  const designAdd = editor.querySelector('#design-add');
  const tabs = [...editor.querySelectorAll('.editor-tabs [role="tab"]')];
  const preview = editor.querySelector('#editor-preview');
  const previewSubject = editor.querySelector('#preview-subject');
  const previewBlocks = editor.querySelector('#preview-blocks');
  const status = editor.querySelector('#editor-status');
  const dirtyLabel = editor.querySelector('#editor-dirty');
  const save = editor.querySelector('#editor-save');
  const undo = editor.querySelector('#editor-undo');
  const redo = editor.querySelector('#editor-redo');
  const libraryPanel = editor.querySelector('#library-panel');
  const libraryList = editor.querySelector('#saved-blocks');
  const dialog = document.querySelector('#editor-dialog');
  const dialogForm = dialog.querySelector('form');
  const dialogInput = dialogForm.elements.library_name;
  const dialogError = dialog.querySelector('#editor-dialog-error');
  const dialogConfirm = dialog.querySelector('#editor-dialog-confirm');
  const picker = document.querySelector('#image-picker');
  const imageSearch = picker.querySelector('#image-search');
  const imageChoices = picker.querySelector('#image-choices');
  const pickerStatus = picker.querySelector('#image-picker-status');
  const networks = ['Instagram', 'Facebook', 'LinkedIn', 'YouTube', 'X'];
  const sectionTypes = ['header', 'footer', 'callout', 'article'];
  const blockTypes = {
    heading: {label: 'Heading', limit: 120},
    text: {label: 'Text', limit: 1200},
    button: {label: 'Button', limit: 80},
    divider: {label: 'Divider'},
    spacer: {label: 'Spacer'},
    image: {label: 'Image', images: ['Image']},
    'image-pair': {label: 'Two images', images: ['First image', 'Second image']},
    'image-text': {label: 'Image + text', images: ['Image'], limit: 1200},
    columns: {label: 'Two text columns', limit: 1200},
    list: {label: 'Bulleted list', limit: 1200},
    quote: {label: 'Quote', limit: 1200},
    link: {label: 'Text link', limit: 80},
    'linked-image': {label: 'Clickable image', images: ['Image'], link: true, requiredLink: true},
    numbered: {label: 'Numbered list', limit: 1200},
    header: {label: 'Brand header', limit: 1200, defaults: {title: 'Your brand', text: 'News and updates from our team.'}},
    callout: {label: 'Callout', limit: 1200, defaults: {title: 'Worth a look', text: 'Highlight an important detail for readers.'}},
    article: {label: 'Article', limit: 1200, link: true, defaults: {title: 'Article headline', text: 'Summarize the story in a few sentences.'}},
    social: {label: 'Social links'},
    footer: {label: 'Contact footer', limit: 1200, defaults: {title: 'Your organization', text: 'Add your mailing address and contact details.'}},
  };
  for (const button of editor.querySelectorAll('[data-weights]')) {
    blockTypes[button.dataset.add] = {label: button.textContent, limit: 1200, count: button.dataset.weights.split(' ').length};
  }
  const starterLayouts = {
    welcome: {label: 'Welcome', theme: 'forest', subject: 'Welcome to our list', blocks: [
      {type: 'heading', text: 'Welcome aboard'},
      {type: 'text', text: 'Thanks for signing up. Here is what you can look forward to.'},
      {type: 'button', text: 'Get started', url: ''},
    ]},
    newsletter: {label: 'Newsletter', theme: 'indigo', subject: 'This week’s updates', blocks: [
      {type: 'heading', text: 'This week’s updates'},
      {type: 'text', text: 'Introduce your main story.'},
      {type: 'divider'},
      {type: 'heading', text: 'Also worth a look'},
      {type: 'text', text: 'Share another update with your readers.'},
    ]},
    announcement: {label: 'Announcement', theme: 'berry', subject: 'Something new is here', blocks: [
      {type: 'heading', text: 'Something new is here'},
      {type: 'text', text: 'Explain what is new and why it matters.'},
      {type: 'button', text: 'Learn more', url: ''},
    ]},
    product: {label: 'Product launch', theme: 'berry', subject: 'Introducing our latest release', blocks: [
      {type: 'header', title: 'Introducing our latest release', text: 'Share what is new and who it helps.'},
      {type: 'callout', title: 'What you can do', text: 'Highlight the most useful improvement.'},
      {type: 'button', text: 'Explore the release', url: ''},
      {type: 'footer', title: 'Your organization', text: 'Add your mailing address and contact details.'},
    ]},
    event: {label: 'Event invitation', theme: 'forest', subject: 'You are invited', blocks: [
      {type: 'header', title: 'You are invited', text: 'Introduce the event and who should attend.'},
      {type: 'callout', title: 'When and where', text: 'Add the date, time and location.'},
      {type: 'button', text: 'Register', url: ''},
      {type: 'footer', title: 'Your organization', text: 'Add your mailing address and contact details.'},
    ]},
    feedback: {label: 'Customer feedback', theme: 'forest', subject: 'How was your experience?', blocks: [
      {type: 'heading', text: 'How did we do?'},
      {type: 'text', text: 'What worked for you, and what should we improve? We read every response.'},
      {type: 'button', text: 'Give feedback', url: ''},
    ]},
    poll: {label: 'Reader poll', theme: 'indigo', subject: 'What should we cover next?', blocks: [
      {type: 'heading', text: 'Help choose our next topic'},
      {type: 'text', text: 'Vote for a topic or suggest an idea for a future edition.'},
      {type: 'button', text: 'Open the poll', url: ''},
    ]},
    digest: {label: 'Editorial digest', theme: 'ink', subject: 'The latest from our team', blocks: [
      {type: 'header', title: 'The latest from our team', text: 'Introduce this edition.'},
      {type: 'article', title: 'Top story', text: 'Add a short summary.', url: ''},
      {type: 'article', title: 'Also worth reading', text: 'Add a second story.', url: ''},
      {type: 'footer', title: 'Your organization', text: 'Add your mailing address and contact details.'},
    ]},
  };
  const mergeExamples = {first_name: 'Alex', email: 'preview@recipient.example.test'};
  const settings = ['name', 'subject', 'theme', 'font', 'personalize'];
  const history = [];
  let historyIndex = -1;
  let blocks = [];
  let activeBlock = null;
  let library = [];
  let dragging = null;
  let dropTarget = null;
  let initial = '';
  let saving = false;
  let dialogAction = null;
  let uploading = 0;
  let pickerRequest = 0;
  let pickerImages = [];
  let useImage = null;

  function announce(message) {
    status.textContent = message;
  }

  function selectTab(tab, focus = false) {
    for (const choice of tabs) {
      const selected = choice === tab;
      choice.setAttribute('aria-selected', String(selected));
      choice.tabIndex = selected ? 0 : -1;
      document.getElementById(choice.getAttribute('aria-controls')).hidden = !selected;
    }
    if (focus) tab.focus();
  }

  for (const [index, tab] of tabs.entries()) {
    tab.addEventListener('click', () => selectTab(tab));
    tab.addEventListener('keydown', event => {
      const target = {ArrowRight: (index + 1) % tabs.length, ArrowLeft: (index + tabs.length - 1) % tabs.length,
        Home: 0, End: tabs.length - 1}[event.key];
      if (target === undefined) return;
      event.preventDefault();
      selectTab(tabs[target], true);
    });
  }
  designAdd.addEventListener('click', () => selectTab(tabs[0], true));
  editor.querySelector('#choose-layout').addEventListener('click', () => selectTab(tabs[1], true));

  function normalize(block) {
    const spec = blockTypes[block.type];
    const entry = {type: block.type};
    if (spec.limit) entry.text = String(block.text ?? '');
    if (sectionTypes.includes(block.type)) entry.title = String(block.title ?? '');
    if (block.type === 'social') for (const name of networks) entry[name] = String(block[name] ?? '');
    for (let i = 2; i <= (spec.count || 0); i++) entry['text' + i] = String(block['text' + i] ?? '');
    if (block.type === 'columns') entry.text2 = String(block.text2 ?? '');
    if (block.type === 'button' || block.type === 'link' || spec.link) entry.url = String(block.url ?? '');
    for (const [index] of (spec.images ?? []).entries()) {
      const suffix = index ? '2' : '';
      entry['image' + suffix] = String(block['image' + suffix] ?? '');
      entry['alt' + suffix] = String(block['alt' + suffix] ?? '');
    }
    return entry;
  }

  function hasContent(block) {
    return Object.values(block).slice(1).some(value => value.trim());
  }

  try {
    const parsed = JSON.parse(state.value);
    if (Array.isArray(parsed)) {
      blocks = parsed.filter(block => block && Object.hasOwn(blockTypes, block.type)).slice(0, 12).map(normalize);
    }
    library = JSON.parse(editor.querySelector('#editor-library').value);
  } catch {
    announce('Some editor data could not be loaded.');
  }

  function text(tag, value, className) {
    const node = document.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function previewText(value) {
    if (!editor.elements.personalize.checked) return value;
    return value.replace(/\{\{(first_name|email)\}\}/g, (_, field) => mergeExamples[field]);
  }

  function snapshot() {
    const values = Object.fromEntries(settings.map(name => {
      const input = editor.elements[name];
      return [name, input.type === 'checkbox' ? input.checked : input.value];
    }));
    return JSON.stringify({blocks, values});
  }

  function changed() {
    return editor.dataset.draft === 'dirty' || snapshot() !== initial;
  }

  function syncHistory() {
    const current = snapshot();
    if (current !== history[historyIndex]) {
      history.splice(historyIndex + 1);
      history.push(current);
      if (history.length > 40) history.shift();
      historyIndex = history.length - 1;
    }
    updateControls();
  }

  function updateControls() {
    undo.disabled = historyIndex < 1;
    redo.disabled = historyIndex >= history.length - 1;
  }

  function stepHistory(amount) {
    syncHistory();
    const next = historyIndex + amount;
    if (next < 0 || next >= history.length) return;
    const saved = JSON.parse(history[next]);
    historyIndex = next;
    const selected = blocks.indexOf(activeBlock);
    blocks = saved.blocks;
    activeBlock = blocks[selected] ?? null;
    for (const [name, value] of Object.entries(saved.values)) {
      const input = editor.elements[name];
      if (input.type === 'checkbox') input.checked = value;
      else input.value = value;
    }
    buildCanvas();
    updateControls();
    const nextControl = amount < 0 ? undo : redo;
    if (nextControl.disabled) focusBlock(Math.max(0, selected));
    announce(amount < 0 ? 'Change undone.' : 'Change redone.');
  }

  function refreshPreview() {
    state.value = JSON.stringify(blocks);
    preview.dataset.font = editor.elements.font.value;
    preview.dataset.theme = editor.elements.theme.value;
    previewSubject.textContent = previewText(editor.elements.subject.value) || 'Subject preview';
    dirtyLabel.textContent = changed() ? 'Unsaved changes' : '';
    previewBlocks.replaceChildren();
    for (const [index, block] of blocks.entries()) {
      const rendered = renderBlock(block);
      canvas.children[index]?.querySelector('.visual-face')?.replaceChildren(rendered.cloneNode(true));
      previewBlocks.append(rendered);
    }
    if (!blocks.length) previewBlocks.append(text('p', 'Your email preview will appear here.', 'preview-empty'));
  }

  function renderBlock(block) {
    const output = document.createDocumentFragment();
      if (block.type === 'divider') {
        output.append(document.createElement('hr'));
      } else if (block.type === 'heading') {
        output.append(text('h3', previewText(block.text) || 'Heading'));
      } else if (block.type === 'text') {
        output.append(text('p', previewText(block.text) || 'Text block', 'preview-paragraph'));
      } else if (block.type === 'list' || block.type === 'numbered') {
        const list = document.createElement(block.type === 'list' ? 'ul' : 'ol');
        for (const line of (previewText(block.text) || 'List item').split('\n')) {
          if (line.trim()) list.append(text('li', line));
        }
        output.append(list);
      } else if (block.type === 'quote') {
        output.append(text('blockquote', previewText(block.text) || 'Quote', 'preview-quote'));
      } else if (block.type === 'link') {
        output.append(text('p', previewText(block.text) || 'Text link', 'preview-link'));
      } else if (block.type === 'spacer') {
        output.append(text('div', '', 'preview-spacer'));
      } else if (block.type === 'image' || block.type === 'linked-image') {
        output.append(previewImage(block.image, block.alt));
      } else if (sectionTypes.includes(block.type)) {
        const section = text('div', '', 'preview-section preview-' + block.type);
        section.append(text('h3', previewText(block.title) || blockTypes[block.type].label),
          text('p', previewText(block.text), 'preview-paragraph'));
        if (block.url) section.append(text('span', 'Read more', 'preview-link'));
        output.append(section);
      } else if (block.type === 'social') {
        output.append(text('p', networks.filter(name => block[name]).join(' · ') || 'Social links', 'preview-link'));
      } else if (blockTypes[block.type].count) {
        const container = text('div', '', 'preview-columns preview-' + block.type);
        for (let i = 1; i <= blockTypes[block.type].count; i++) {
          container.append(text('p', previewText(block[i === 1 ? 'text' : 'text' + i]) || 'Column ' + i, 'preview-paragraph'));
        }
        output.append(container);
      } else if (['image-pair', 'image-text', 'columns'].includes(block.type)) {
        const columns = text('div', '', 'preview-columns');
        const first = block.type === 'columns' ? text('p', previewText(block.text) || 'First column', 'preview-paragraph')
          : previewImage(block.image, block.alt);
        const second = block.type === 'image-pair' ? previewImage(block.image2, block.alt2)
          : text('p', previewText(block.type === 'columns' ? block.text2 : block.text) || 'Second column', 'preview-paragraph');
        columns.append(first, second);
        output.append(columns);
      } else {
        output.append(text('span', previewText(block.text) || 'Button', 'preview-button'));
      }
      return output;
  }

  function previewImage(id, alt) {
    if (!/^[0-9a-f]{64}$/.test(id)) return text('div', 'Choose an image', 'preview-image-placeholder');
    const image = document.createElement('img');
    image.className = 'preview-image';
    image.src = '/templates/images/' + id;
    image.alt = previewText(alt);
    return image;
  }

  function control(label, name, handler, options = {}) {
    const button = text('button', label, 'quiet');
    button.type = 'button';
    button.setAttribute('aria-label', name);
    button.disabled = Boolean(options.disabled);
    button.addEventListener('click', handler);
    return button;
  }

  function field(block, property, nodeType, label, limit) {
    const wrapper = text('label', label);
    const input = document.createElement(nodeType);
    if (nodeType === 'input' && (property === 'url' || networks.includes(property))) input.type = 'url';
    if (nodeType === 'textarea') input.rows = 3;
    input.value = block[property];
    input.maxLength = limit;
    input.required = !networks.includes(property) && (property !== 'url' || block.type === 'link' || blockTypes[block.type].requiredLink);
    input.addEventListener('input', () => {
      block[property] = input.value;
      updateCaption(block);
      refreshPreview();
    });
    input.addEventListener('change', syncHistory);
    wrapper.append(input);
    return wrapper;
  }

  async function prepareImage(file) {
    if (!['image/png', 'image/jpeg'].includes(file.type) || file.size > 10 * 1024 * 1024) {
      throw new Error('Choose a PNG or JPEG file up to 10 MB.');
    }
    const bitmap = await createImageBitmap(file);
    try {
      if (file.size <= 65536) return file;
      const resized = document.createElement('canvas');
      const context = resized.getContext('2d', {alpha: false});
      for (const max of [900, 650, 450, 300]) {
        const scale = Math.min(1, max / Math.max(bitmap.width, bitmap.height));
        resized.width = Math.max(1, Math.round(bitmap.width * scale));
        resized.height = Math.max(1, Math.round(bitmap.height * scale));
        context.fillStyle = '#ffffff';
        context.fillRect(0, 0, resized.width, resized.height);
        context.drawImage(bitmap, 0, 0, resized.width, resized.height);
        const blob = await new Promise(resolve => resized.toBlob(resolve, 'image/jpeg', 0.78));
        if (blob && blob.size <= 65536) return blob;
      }
      throw new Error('Choose a smaller image.');
    } finally {
      bitmap.close();
    }
  }

  function imageField(block, property, label) {
    const wrapper = text('label', block[property] ? 'Replace ' + label.toLowerCase() : 'Upload ' + label.toLowerCase(), 'editor-upload');
    const upload = document.createElement('input');
    upload.type = 'file';
    upload.accept = 'image/png,image/jpeg';
    function selectImage(id) {
      if (!blocks.includes(block)) return;
      syncHistory();
      block[property] = id;
      updateCaption(block);
      refreshPreview();
      syncHistory();
      wrapper.firstChild.textContent = 'Replace ' + label.toLowerCase();
      announce('Image added. Describe it in the alt text field.');
    }
    upload.addEventListener('change', async () => {
      if (!upload.files.length) return;
      uploading++;
      save.disabled = true;
      upload.disabled = true;
      announce('Preparing image…');
      try {
        const file = upload.files[0];
        const body = await prepareImage(file);
        const response = await fetch('/templates/images', {method: 'POST', body,
          headers: {'X-ESP-CSRF': editor.elements.csrf.value, 'X-ESP-Image-Name': encodeURIComponent(file.name.slice(0, 120))}});
        if (response.status === 403) throw new Error('Sign in again to upload images.');
        const result = await response.json();
        if (!response.ok) throw new Error(result.error);
        selectImage(result.id);
      } catch (error) {
        announce(error.message || 'The image could not be uploaded.');
      } finally {
        uploading--;
        save.disabled = uploading > 0;
        upload.value = '';
        upload.disabled = false;
      }
    });
    wrapper.append(upload);
    const group = text('div', '', 'image-field');
    group.append(wrapper, control('Choose saved image', 'Choose saved ' + label.toLowerCase(), () => openImagePicker(selectImage)));
    return group;
  }

  function showImageChoices() {
    imageChoices.replaceChildren();
    for (const image of pickerImages) {
      const name = image.name || 'Image ' + image.id.slice(0, 8);
      if (!name.toLowerCase().includes(imageSearch.value.trim().toLowerCase())) continue;
      const button = control('', 'Use ' + name, () => {
        useImage(image.id);
        picker.close();
      });
      const thumbnail = previewImage(image.id, '');
      thumbnail.loading = 'lazy';
      button.append(thumbnail, text('span', name));
      imageChoices.append(button);
    }
    pickerStatus.textContent = imageChoices.childElementCount ? '' : 'No matching workspace images.';
  }

  async function openImagePicker(selectImage) {
    useImage = selectImage;
    const request = ++pickerRequest;
    pickerImages = [];
    imageSearch.value = '';
    imageSearch.disabled = true;
    imageChoices.replaceChildren();
    pickerStatus.textContent = 'Loading workspace images…';
    picker.showModal();
    try {
      const response = await fetch('/templates/images');
      if (!response.ok) throw new Error('The image library could not be loaded.');
      const result = await response.json();
      if (!picker.open || request !== pickerRequest) return;
      pickerImages = result.images;
      imageSearch.disabled = false;
      imageSearch.focus();
      showImageChoices();
    } catch (error) {
      if (picker.open && request === pickerRequest) pickerStatus.textContent = error.message;
    }
  }
  imageSearch.addEventListener('input', showImageChoices);

  function focusBlock(index) {
    const card = canvas.children[index];
    (card?.querySelector('.block-edit, summary') ?? designAdd).focus();
  }

  function blockCaption(block) {
    if (block.type === 'social') return networks.filter(name => block[name]).join(', ') || 'Add your social profiles';
    const content = block.title || block.alt || block.text || block.alt2;
    if (content) return content.trim().replace(/\s+/g, ' ').slice(0, 110);
    if (blockTypes[block.type].images) return block.image ? 'Image selected' : 'Choose an image';
    return blockTypes[block.type].limit ? 'Add content' : '';
  }

  function updateCaption(block) {
    const caption = canvas.children[blocks.indexOf(block)]?.querySelector('.block-caption');
    if (caption) caption.textContent = blockCaption(block);
  }

  function selectBlock(block) {
    activeBlock = block;
    for (const [index, card] of [...canvas.children].entries()) {
      const panel = card.querySelector('.block-fields');
      if (!panel) continue;
      const selected = blocks[index] === activeBlock;
      panel.hidden = !selected;
      card.classList.toggle('is-active', selected);
      card.querySelector('.block-edit').setAttribute('aria-expanded', String(selected));
    }
  }

  function changeBlocks(change) {
    setPreviewMode(false);
    syncHistory();
    change();
    buildCanvas();
    syncHistory();
  }

  function move(from, to) {
    if (from === to || to < 0 || to >= blocks.length) return;
    const block = blocks[from];
    changeBlocks(() => {
      blocks.splice(from, 1);
      blocks.splice(to, 0, block);
    });
    focusBlock(to);
    announce(blockTypes[block.type].label + ' moved to position ' + (to + 1) + '.');
  }

  function insert(block, index = blocks.length) {
    if (blocks.length >= 12) return;
    changeBlocks(() => {
      activeBlock = normalize(block);
      blocks.splice(index, 0, activeBlock);
    });
    const card = canvas.children[index];
    const input = card.querySelector('input,textarea');
    if (input) input.focus();
    else focusBlock(index);
    announce(blockTypes[block.type].label + ' added.');
  }

  function showDialog(title, copy, label, action, {name = null, destructive = false} = {}) {
    dialog.querySelector('#editor-dialog-title').textContent = title;
    dialog.querySelector('#editor-dialog-copy').textContent = copy;
    dialog.querySelector('#editor-dialog-name').hidden = name === null;
    dialogInput.required = name !== null;
    dialogInput.value = name ?? '';
    dialogConfirm.textContent = label;
    dialogConfirm.classList.toggle('danger', destructive);
    dialogError.textContent = '';
    dialogAction = action;
    dialog.showModal();
    (name === null ? dialog.querySelector('#editor-dialog-cancel') : dialogInput).focus();
  }

  async function updateLibrary(fields) {
    const response = await fetch('/templates/library', {
      method: 'POST',
      credentials: 'same-origin',
      body: new URLSearchParams({...fields, csrf: editor.elements.csrf.value}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error ?? 'The block library request failed.');
    library = data.blocks;
    showLibrary();
  }

  function showLibrary() {
    libraryList.replaceChildren();
    editor.querySelector('#library-count').textContent = String(library.length);
    for (const item of library) {
      const row = document.createElement('div');
      row.className = 'saved-block';
      row.append(text('strong', item.name), text('span', blockTypes[item.block.type].label, 'muted'));
      const add = control('Insert', 'Insert saved block ' + item.name, () => insert(item.block), {disabled: blocks.length >= 12});
      enableBlockDrag(add, item.block);
      row.append(add);
      row.append(control('Remove', 'Remove saved block ' + item.name, () => {
        showDialog('Remove saved block', item.name + ' will be removed from the workspace library.', 'Remove', async () => {
          await updateLibrary({operation: 'remove', id: item.id});
          announce('Saved block removed.');
        }, {destructive: true});
      }));
      libraryList.append(row);
    }
    if (!library.length) libraryList.append(text('p', 'Use a block’s options to save it here.', 'muted'));
  }

  function saveBlock(block) {
    if (!hasContent(block) || Object.entries(block).some(([key, value]) => key !== 'url' && !networks.includes(key) && !value.trim())) {
      announce('Enter the block content before saving it.');
      return;
    }
    showDialog('Save reusable block', 'Make this block available to your workspace.', 'Save block', async () => {
      await updateLibrary({operation: 'save', name: dialogInput.value, blocks: JSON.stringify([block])});
      libraryPanel.open = true;
      announce('Block saved to the library.');
    }, {name: blockTypes[block.type].label});
  }

  dialog.querySelector('#editor-dialog-cancel').addEventListener('click', () => dialog.close());
  dialog.addEventListener('cancel', event => {
    if (dialogConfirm.disabled) event.preventDefault();
  });
  dialogForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (!dialogAction || dialogConfirm.disabled) return;
    dialogError.textContent = '';
    dialogConfirm.disabled = true;
    const cancel = dialog.querySelector('#editor-dialog-cancel');
    cancel.disabled = true;
    try {
      await dialogAction();
      dialog.close();
    } catch (error) {
      dialogError.textContent = error instanceof Error ? error.message : 'Try the operation again.';
    } finally {
      dialogConfirm.disabled = false;
      cancel.disabled = false;
    }
  });

  function resetDrag() {
    if (dropTarget) dropTarget.classList.remove('drop-target');
    dropTarget = null;
    dragging = null;
    canvas.classList.remove('is-inserting');
    dropEnd.hidden = editor.classList.contains('clean-preview') || blocks.length >= 12;
  }

  function startDrag(event, item) {
    dragging = item;
    const moving = typeof item === 'number';
    canvas.classList.toggle('is-inserting', !moving);
    dropEnd.hidden = false;
    event.dataTransfer.setData('text/plain', moving ? String(item) : item.type);
    event.dataTransfer.effectAllowed = moving ? 'move' : 'copy';
  }

  function enableBlockDrag(button, block) {
    button.draggable = !button.disabled;
    button.addEventListener('dragstart', event => startDrag(event, block));
    button.addEventListener('dragend', resetDrag);
  }

  function allowDrop(event) {
    if (dragging === null) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = typeof dragging === 'number' ? 'move' : 'copy';
    if (dropTarget) dropTarget.classList.remove('drop-target');
    dropTarget = event.currentTarget;
    dropTarget.classList.add('drop-target');
  }

  function dropBlock(event, index) {
    if (dragging === null) return;
    event.preventDefault();
    const from = dragging;
    resetDrag();
    if (typeof from === 'number') move(from, Math.min(index, blocks.length - 1));
    else insert(from, index);
  }

  function buildCanvas() {
    canvas.replaceChildren();
    for (const [index, block] of blocks.entries()) {
      const spec = blockTypes[block.type];
      const card = document.createElement('section');
      card.className = 'editor-block';
      const titleRow = document.createElement('div');
      titleRow.className = 'block-bar';
      const handle = text('span', '', 'drag-handle');
      handle.draggable = true;
      handle.setAttribute('aria-hidden', 'true');
      handle.title = 'Drag to reorder';
      handle.addEventListener('dragstart', event => startDrag(event, index));
      handle.addEventListener('dragend', resetDrag);
      card.addEventListener('dragover', allowDrop);
      card.addEventListener('drop', event => dropBlock(event, index));
      const label = spec.label + ' block ' + (index + 1);
      const editable = Boolean(spec.limit || spec.images || block.type === 'social');
      const identity = text(editable ? 'button' : 'div', '', editable ? 'block-edit' : 'block-identity');
      identity.append(text('span', spec.label, 'block-title'), text('span', blockCaption(block), 'block-caption'));
      const fields = text('div', '', 'block-fields');
      fields.id = 'editor-block-fields-' + index;
      if (editable) {
        identity.type = 'button';
        identity.setAttribute('aria-label', 'Edit ' + label);
        identity.setAttribute('aria-controls', fields.id);
        identity.addEventListener('click', () => selectBlock(activeBlock === block ? null : block));
      }
      const options = document.createElement('details');
      options.className = 'block-options';
      options.setAttribute('name', 'editor-block-options');
      const summary = text('summary', '', 'button quiet');
      summary.setAttribute('aria-label', 'Options for ' + label);
      summary.title = 'Block options';
      const actions = text('div', '', 'block-actions');
      actions.append(control('Move up', 'Move up ' + label, () => move(index, index - 1), {disabled: index === 0}),
        control('Move down', 'Move down ' + label, () => move(index, index + 1), {disabled: index === blocks.length - 1}),
        control('Duplicate', 'Duplicate ' + label, () => insert(block, index + 1), {disabled: blocks.length >= 12}),
        control('Save block', 'Save reusable ' + label, () => saveBlock(block)),
        control('Remove', 'Remove ' + label, () => {
          changeBlocks(() => {
            blocks.splice(index, 1);
            if (activeBlock === block) activeBlock = null;
          });
          focusBlock(Math.min(index, blocks.length - 1));
          announce(spec.label + ' removed.');
        })
      );
      options.append(summary, actions);
      titleRow.append(handle, identity, options);
      const face = text('div', '', 'visual-face');
      card.append(titleRow, face);
      if (editable) {
        face.addEventListener('click', () => {
          if (face.querySelector('.inline-copy')) return;
          selectBlock(block);
          const source = fields.querySelector('input, textarea, select');
          if (!['heading', 'text', 'quote'].includes(block.type) || !source) {
            source?.focus();
            return;
          }
          const inline = document.createElement(block.type === 'heading' ? 'input' : 'textarea');
          inline.className = 'inline-copy inline-' + block.type;
          inline.setAttribute('aria-label', 'Edit ' + label + ' on canvas');
          inline.value = block.text;
          inline.maxLength = source.maxLength;
          if (inline.tagName === 'TEXTAREA') inline.rows = Math.min(12, Math.max(3, block.text.split('\n').length));
          card.classList.add('is-inline');
          face.replaceChildren(inline);
          inline.focus();
          inline.addEventListener('input', () => {
            source.value = block.text = inline.value;
            state.value = JSON.stringify(blocks);
            updateCaption(block);
            dirtyLabel.textContent = changed() ? 'Unsaved changes' : '';
          });
          inline.addEventListener('blur', () => { card.classList.remove('is-inline'); syncHistory(); refreshPreview(); }, {once:true});
          inline.addEventListener('keydown', event => {
            if (event.key === 'Escape' || (event.key === 'Enter' && block.type === 'heading')) {
              event.preventDefault();
              identity.focus();
            }
          });
        });
      }
      for (const [position, label] of (spec.images ?? []).entries()) {
        const suffix = position ? '2' : '';
        fields.append(imageField(block, 'image' + suffix, label), field(block, 'alt' + suffix, 'input', label + ' alt text', 160));
      }
      if (sectionTypes.includes(block.type)) fields.append(field(block, 'title', 'input', spec.label + ' title', 120));
      if (block.type === 'social') for (const network of networks) fields.append(field(block, network, 'input', network + ' URL', 300));
      if (spec.limit) {
        const label = ['list', 'numbered'].includes(block.type) ? 'List items, one per line' : block.type === 'columns' ? 'First column' : spec.label + ' content';
        fields.append(field(block, 'text', spec.limit === 1200 ? 'textarea' : 'input', label, spec.limit));
      }
      for (let i = 2; i <= (spec.count || 0); i++) fields.append(field(block, 'text' + i, 'textarea', 'Column ' + i, 1200));
      if (block.type === 'columns') fields.append(field(block, 'text2', 'textarea', 'Second column', 1200));
      if (block.type === 'button' || block.type === 'link' || spec.link) fields.append(field(block, 'url', 'input', spec.label + ' URL', 500));
      if (editable) card.append(fields);
      canvas.append(card);
    }
    for (const button of editor.querySelectorAll('[data-add]')) {
      button.disabled = blocks.length >= 12;
      button.draggable = !button.disabled;
    }
    selectBlock(activeBlock);
    dropEnd.hidden = editor.classList.contains('clean-preview') || blocks.length >= 12;
    designAdd.disabled = blocks.length >= 12;
    emptyDesign.hidden = blocks.length > 0;
    dropLabel.hidden = blocks.length === 0;
    dropEnd.classList.toggle('is-empty', blocks.length === 0);
    showLibrary();
    refreshPreview();
  }

  // Small line drawings show the structure of each content block.
  const tilePaths = {
    heading:'M4 5v14M14 5v14M4 12h10M18 8l3-2v13',
    text:'M3 5h18M3 10h15M3 15h18M3 20h11',
    image:'M3 3h18v18H3z M4 18l6-7 4 4 3-3 4 5 M15 7h2',
    button:'M3 7h18v10H3z M8 12h8',
    list:'M3 6h2M8 6h13M3 12h2M8 12h13M3 18h2M8 18h13',
    divider:'M2 12h20', spacer:'M4 3h16M4 21h16M12 6v12M9 9l3-3 3 3M9 15l3 3 3-3',
    quote:'M3 7h7v8l-4 4M14 7h7v8l-4 4',
    numbered:'M3 4h1v5M8 7h13M2 13h4l-4 5h4M8 16h13',
    link:'M9 7l2-2a5 5 0 017 7l-2 2M15 17l-2 2a5 5 0 01-7-7l2-2M8 16l8-8',
    header:'M3 4h18v5H3z M4 14h12M4 18h8', footer:'M3 15h18v5H3z M4 5h14M4 10h10',
    callout:'M3 4h18v13h-9l-5 4v-4H3z M7 9h10M7 13h6',
    article:'M3 3h18v18H3z M6 7h12M6 11h5v6H6z M14 11h4M14 15h4',
    social:'M4 11l13-7M4 11l13 8M2 9h4v4H2zM16 2h4v4h-4zM16 17h4v4h-4z',
    'linked-image':'M3 4h14v12H3z M4 14l5-6 5 5 M13 20l8-8 M16 12h5v5',
    'image-pair':'M2 5h9v14H2z M13 5h9v14h-9z M3 15l3-5 4 5 M14 15l3-5 4 5',
    'image-text':'M2 5h10v14H2z M3 16l4-6 4 5 M15 7h7M15 12h7M15 17h5'
  };
  for (const tile of editor.querySelectorAll('[data-add]')) {
    const type = tile.dataset.add;
    const symbol = text('span', '', 'palette-symbol');
    symbol.setAttribute('aria-hidden','true');
    if (type.startsWith('columns')) {
      for (const weight of (tile.dataset.weights || '1 1').split(' ')) symbol.append(text('i','', 'column-weight-' + weight));
    } else {
      const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
      svg.setAttribute('viewBox','0 0 24 24');
      const line = document.createElementNS(svg.namespaceURI,'path');
      line.setAttribute('d',tilePaths[type]);
      svg.append(line);
      symbol.append(svg);
    }
    tile.prepend(symbol);
  }

  const mode = editor.querySelector('#canvas-mode');
  function setPreviewMode(clean) {
    editor.classList.toggle('clean-preview', clean);
    canvas.hidden = clean;
    previewBlocks.hidden = !clean;
    dropEnd.hidden = clean || blocks.length >= 12;
    mode.setAttribute('aria-pressed', String(clean));
    mode.textContent = clean ? 'Resume editing' : 'Preview email';
  }
  mode.addEventListener('click', () => setPreviewMode(previewBlocks.hidden));
  for (const button of editor.querySelectorAll('[data-starter]')) {
    const sample = button.querySelector('.layout-sample');
    if (!sample) continue;
    for (const item of starterLayouts[button.dataset.starter].blocks) sample.append(renderBlock(item));
  }

  canvas.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    const menu = event.target.closest('.block-options[open]');
    if (!menu) return;
    menu.open = false;
    menu.querySelector('summary').focus();
  });

  for (const button of editor.querySelectorAll('[data-add]')) {
    const type = button.dataset.add;
    const block = {type, ...blockTypes[type].defaults};
    button.addEventListener('click', () => insert(block));
    enableBlockDrag(button, block);
  }
  dropEnd.addEventListener('dragover', allowDrop);
  dropEnd.addEventListener('drop', event => dropBlock(event, blocks.length));

  const feedFile = editor.querySelector('#feed-file');
  const feedResults = editor.querySelector('#feed-results');
  const feedStatus = editor.querySelector('#feed-status');
  feedFile.addEventListener('change', async () => {
    const file = feedFile.files[0];
    feedResults.replaceChildren();
    feedStatus.textContent = '';
    if (!file) return;
    if (file.size > 131072) {
      feedStatus.textContent = 'Choose a feed file under 128 KB.';
      return;
    }
    try {
      const source = await file.text();
      if (feedFile.files[0] !== file) return;
      if (/<!DOCTYPE|<!ENTITY/i.test(source)) throw new Error('Choose an RSS or Atom file without a document type or entities.');
      const xml = new DOMParser().parseFromString(source, 'application/xml');
      const root = xml.documentElement;
      if (xml.querySelector('parsererror') || !['rss', 'feed'].includes(root.localName)) throw new Error('Choose a valid RSS or Atom file.');
      const rss = root.localName === 'rss';
      const channel = rss ? [...root.children].find(node => node.localName === 'channel') : root;
      const entries = [...(channel?.children ?? [])].filter(node => node.localName === (rss ? 'item' : 'entry')).slice(0, 20);
      const children = (entry, key) => [...entry.children].filter(node => node.localName === key);
      for (const entry of entries) {
        const title = (children(entry, 'title')[0]?.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 120);
        if (!title) continue;
        const description = (children(entry, rss ? 'description' : 'summary')[0]?.textContent || '')
          .replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 1200);
        const entryLink = children(entry, 'link').find(node => rss || ['', 'alternate'].includes(node.getAttribute('rel') || ''));
        const href = (rss ? entryLink?.textContent : entryLink?.getAttribute('href'))?.trim() || '';
        let url = '';
        try {
          const parsed = new URL(href);
          if (href.length <= 500 && parsed.protocol === 'https:' && !parsed.username && !parsed.password && !parsed.port
              && /\.[a-z][a-z0-9-]*$/i.test(parsed.hostname)) url = parsed.href;
        } catch { /* An article can be inserted without a link. */ }
        const controlButton = control('Add article', 'Add article ' + title, () => {
          if (blocks.length >= 12) {
            feedStatus.textContent = 'Remove a block before adding another article.';
            return;
          }
          insert({type: 'article', title, text: description || title, url});
          feedStatus.textContent = 'Article added.';
        });
        const row = text('div', '', 'saved-block');
        row.append(text('strong', title), controlButton);
        feedResults.append(row);
      }
      if (!feedResults.childElementCount) feedStatus.textContent = 'The feed contains no titled stories.';
    } catch (error) {
      feedStatus.textContent = error.message;
    }
  });

  const ai = editor.querySelector('#ai-panel');
  if (ai) {
    const generate = ai.querySelector('#ai-generate');
    const available = ai.querySelector('#ai-credits');
    const brief = ai.querySelector('#ai-brief');
    const tone = ai.querySelector('#ai-tone');
    const aiStatus = ai.querySelector('#ai-status');
    const result = ai.querySelector('#ai-result');
    let lastRequest;
    let draft;
    generate.addEventListener('click', async () => {
      if (!brief.value.trim()) {
        aiStatus.textContent = 'Write a brief first.';
        brief.focus();
        return;
      }
      const requestBody = JSON.stringify([brief.value, tone.value]);
      if (lastRequest?.body !== requestBody) lastRequest = {body: requestBody, id: crypto.randomUUID().replaceAll('-', '')};
      aiStatus.textContent = 'Writing a draft…';
      generate.disabled = true;
      try {
        const response = await fetch('/templates/ai', {method: 'POST', body: new URLSearchParams({
          csrf: editor.elements.csrf.value, request: lastRequest.id, brief: brief.value, tone: tone.value,
        })});
        const payload = await response.json();
        if (Number.isInteger(payload.credits)) available.textContent = payload.credits;
        if (!response.ok) {
          if (response.status < 500 && payload.error !== 'This draft is already being generated.') lastRequest = null;
          throw new Error(payload.error);
        }
        lastRequest = null;
        draft = payload.draft;
        ai.querySelector('#ai-result-subject').textContent = 'Subject: ' + draft.subject;
        ai.querySelector('#ai-result-body').textContent = draft.heading + '\n\n' + draft.body;
        result.hidden = false;
        aiStatus.textContent = 'Review the draft before adding it to the email.';
      } catch (error) {
        aiStatus.textContent = error.message || 'Drafting failed. Try again.';
      } finally {
        generate.disabled = Number(available.textContent) <= 0;
      }
    });
    ai.querySelector('#ai-insert').addEventListener('click', () => {
      if (!draft || blocks.length > 10) {
        aiStatus.textContent = 'Leave room for two blocks to add the draft.';
        return;
      }
      changeBlocks(() => {
        blocks.push({type: 'heading', text: draft.heading}, {type: 'text', text: draft.body});
        if (!editor.elements.subject.value.trim()) editor.elements.subject.value = draft.subject;
      });
      result.hidden = true;
      draft = null;
      aiStatus.textContent = 'Draft added to the email.';
    });
  }

  for (const button of editor.querySelectorAll('[data-starter]')) {
    button.addEventListener('click', () => {
      const starter = starterLayouts[button.dataset.starter];
      const apply = () => {
        changeBlocks(() => {
          blocks = starter.blocks.map(normalize);
          activeBlock = blocks[0];
          editor.elements.theme.value = starter.theme;
          if (!editor.elements.subject.value.trim()) editor.elements.subject.value = starter.subject;
        });
        selectTab(tabs[0]);
        requestAnimationFrame(() => focusBlock(0));
        announce(starter.label + ' layout applied.');
      };
      if (blocks.some(block => ['divider', 'spacer'].includes(block.type) || hasContent(block))) {
        showDialog('Replace the current blocks?', 'You can undo the change if you want your earlier layout back.', 'Use layout', apply);
      } else {
        apply();
      }
    });
  }

  for (const button of editor.querySelectorAll('[data-width]')) {
    button.addEventListener('click', () => {
      preview.classList.toggle('is-mobile', button.dataset.width === 'mobile');
      for (const option of editor.querySelectorAll('[data-width]')) option.setAttribute('aria-pressed', String(option === button));
    });
  }

  for (const setting of settings) {
    const field = editor.elements[setting];
    field.addEventListener('input', refreshPreview);
    field.addEventListener('change', () => { syncHistory(); refreshPreview(); });
  }
  undo.addEventListener('click', () => stepHistory(-1));
  redo.addEventListener('click', () => stepHistory(1));
  window.addEventListener('beforeunload', event => {
    if (!saving && changed()) {
      event.preventDefault();
      event.returnValue = '';
    }
  });

  editor.addEventListener('submit', event => {
    if (uploading || blocks.length === 0) {
      event.preventDefault();
      announce(uploading ? 'Wait for the image upload to finish.' : 'Add a block or choose a layout to start.');
      return;
    }
    const invalid = [...editor.elements].find(input => input.willValidate && !input.validity.valid);
    if (invalid) {
      setPreviewMode(false);
      event.preventDefault();
      const card = invalid.closest('.editor-block');
      if (card) selectBlock(blocks[[...canvas.children].indexOf(card)]);
      const settingsPanel = invalid.closest('.editor-advanced');
      if (settingsPanel) settingsPanel.open = true;
      announce('Fill in the highlighted field before saving.');
      invalid.reportValidity();
      return;
    }
    const missingImage = blocks.findIndex(block => blockTypes[block.type].images?.some((_, index) =>
      !block[index ? 'image2' : 'image']));
    if (missingImage >= 0) {
      setPreviewMode(false);
      event.preventDefault();
      selectBlock(blocks[missingImage]);
      canvas.children[missingImage].querySelector('input[type="file"]').focus();
      announce('Choose an image for each picture slot before saving.');
      return;
    }
    if (!blocks.some(hasContent)) {
      event.preventDefault();
      announce('Add text, an image, or a link before saving.');
      return;
    }
    refreshPreview();
    const encoded = new URLSearchParams(new FormData(editor)).toString();
    if (encoded.length > 16384) {
      event.preventDefault();
      announce('This design is too large. Shorten some of the content.');
      return;
    }
    saving = true;
  });

  initial = snapshot();
  editor.noValidate = true;
  buildCanvas();
  syncHistory();
  save.disabled = false;
  const params = new URLSearchParams(location.search);
  if (!params.has('template') && params.get('start') === 'gallery') selectTab(tabs[1], true);
  const startingLayout = params.get('start');
  if (!params.has('template') && Object.hasOwn(starterLayouts, startingLayout))
    editor.querySelector('[data-starter="' + startingLayout + '"]').click();
  if (!params.has('template') && params.get('start') === 'basic') editor.querySelector('[data-starter="welcome"]').click();
}
