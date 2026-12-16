import { mountModal } from './modal.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';

const { t } = createTranslator();

/** The transport and server retain responsibility for moderation and permissions. */
export function openChatModeration({ all, confirm, onClose }) {
    const modal = document.createElement('section');
    modal.className = 'table-modal-window chat-moderation-modal';
    const titleId = `chat-moderation-${crypto.randomUUID()}`;
    modal.setAttribute('aria-labelledby', titleId);
    modal.setAttribute('aria-describedby', `${titleId}-description`);
    modal.innerHTML = '<header><strong></strong><button type="button" data-close>×</button></header><div class="table-modal-body"><p></p><p role="alert" hidden></p></div><footer><button type="button" data-chat-cancel></button><button type="button" data-chat-confirm></button></footer>';
    const title = modal.querySelector('strong');
    title.id = titleId;
    title.textContent = t(all ? 'Clear chat history' : 'Delete message');
    const message = modal.querySelector('.table-modal-body > p');
    message.id = `${titleId}-description`;
    message.textContent = t(all
        ? 'Delete all messages from this campaign, including other scenes? This cannot be undone.'
        : 'Delete this message for everyone? This cannot be undone.');
    const close = modal.querySelector('[data-close]');
    close.title = close.ariaLabel = t('Close');
    const cancel = modal.querySelector('[data-chat-cancel]');
    cancel.textContent = t('Cancel');
    cancel.onclick = close.onclick = () => modal.close();
    const remove = modal.querySelector('[data-chat-confirm]');
    remove.textContent = t(all ? 'Delete all messages' : 'Delete message');
    remove.onclick = () => {
        remove.disabled = true;
        const error = modal.querySelector('[role=alert]');
        error.hidden = true;
        try {
            confirm();
            modal.close();
        } catch (reason) {
            error.textContent = reason.message;
            error.hidden = false;
            remove.disabled = false;
        }
    };
    modal.addEventListener('close', onClose, { once: true });
    mountModal(modal);
    cancel.focus();
    return modal;
}
