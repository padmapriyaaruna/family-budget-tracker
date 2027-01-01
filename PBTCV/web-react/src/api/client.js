import axios from 'axios';

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'https://family-budget-api-seyi.onrender.com';

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 60000,
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('bt_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const reqUrl = error?.config?.url || '';
    if (error?.response?.status === 401 && !reqUrl.includes('/api/auth/login')) {
      localStorage.removeItem('bt_token');
      localStorage.removeItem('bt_user');
      localStorage.removeItem('sa_backup_token');
      localStorage.removeItem('sa_backup_user');
      window.dispatchEvent(new CustomEvent('famifi:auth-expired'));
    }
    return Promise.reject(error);
  }
);

export const splitexApi = axios.create({
  baseURL: API_BASE_URL,
  timeout: 60000,
  headers: { 'Content-Type': 'application/json' },
});

splitexApi.interceptors.request.use((config) => {
  const token = localStorage.getItem('sx_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

export const fmtINR = (val) => {
  const n = Number(val) || 0;
  const abs = Math.abs(n).toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return n < 0 ? `-₹${abs}` : `₹${abs}`;
};

export const MONTH_NAMES = [
  '', 'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

export const DEFAULT_SUBCATEGORIES = [
  'Investment', 'School Fee', 'Rent', 'Maintenance',
  'Grocery - Online', 'Grocery - Offline', 'Food - Online', 'Food - Offline',
  'Shopping - Online', 'Shopping - Offline', 'Mobile', 'OTT',
  'Electricity', 'Internet', 'Others', 'Miscalaneous',
];

export const PAYMENT_MODES = ['UPI', 'Credit Card', 'Debit Card', 'Netbanking', 'Cash'];
