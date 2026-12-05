// The support access key is entered once per browser and shared by the support desk and insights.
// ponytail: localStorage, readable by scripts on this origin; move to an httpOnly cookie if reps get real accounts.
const STORAGE = 'anuvadh-support-key';

export const savedSupportKey = () => localStorage.getItem(STORAGE) ?? '';
export const saveSupportKey = key => localStorage.setItem(STORAGE, key);
export const forgetSupportKey = () => localStorage.removeItem(STORAGE);
