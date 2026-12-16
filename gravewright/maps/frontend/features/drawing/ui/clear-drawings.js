import { text as gwText } from '../../../shared/config/i18n/text.js';
import { mountModal } from '/static/gravewright_table/modal.js';

/** Confirm a snapshot of editable drawings; incoming peer rows are left alone. */
export function confirmClearDrawings(count, gm, confirm, closed) {
    const modal = document.createElement('section');
    modal.className = 'table-modal-window drawing-clear-dialog';
    modal.setAttribute('aria-labelledby', 'drawing-clear-title');
    const header = document.createElement('header');
    const title = document.createElement('strong');
    title.id = 'drawing-clear-title';
    title.textContent = gwText('Clear drawings');
    header.append(title);
    const body = document.createElement('div');
    body.className = 'table-modal-body';
    const message = document.createElement('p');
    message.textContent = gwText(gm
        ? 'Remove {0} drawings from this layer? You can undo this action.'
        : 'Remove your {0} drawings from this layer? Other players’ drawings will stay. You can undo this action.', count);
    body.append(message);
    const footer = document.createElement('footer');
    const cancel = document.createElement('button');
    cancel.type = 'button'; cancel.textContent = gwText('Cancel');
    cancel.onclick = () => modal.close();
    const clear = document.createElement('button');
    clear.type = 'button'; clear.textContent = gwText('Clear drawings');
    clear.className = 'drawing-clear-dialog__confirm';
    clear.onclick = () => { confirm(); modal.close(); };
    footer.append(cancel, clear); modal.append(header, body, footer);
    modal.addEventListener('close', closed, {once: true});
    mountModal(modal);
    cancel.focus();
    return modal;
}
