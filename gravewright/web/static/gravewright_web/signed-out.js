// The sign-in page has no session: delete the table copies the last account kept.
import { clearResourceCache } from './resource-cache.js';

void clearResourceCache();
