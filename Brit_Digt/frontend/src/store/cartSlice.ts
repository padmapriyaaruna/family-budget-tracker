import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import type { Product, PricingTier } from '@/types';

interface CartItem {
  product: Product;
  tier:    PricingTier;
}

interface CartState {
  item:        CartItem | null;
  canvasJson:  object | null;
  pdfUrl:      string | null;
  pdfFilename: string | null;
}

const initialState: CartState = {
  item:        null,
  canvasJson:  null,
  pdfUrl:      null,
  pdfFilename: null,
};

const cartSlice = createSlice({
  name: 'cart',
  initialState,
  reducers: {
    setCartItem(state, action: PayloadAction<CartItem>) {
      state.item = action.payload;
    },
    updateTier(state, action: PayloadAction<PricingTier>) {
      if (state.item) state.item.tier = action.payload;
    },
    setCanvasJson(state, action: PayloadAction<object>) {
      state.canvasJson = action.payload;
    },
    setPdfResult(state, action: PayloadAction<{ pdfUrl: string; filename: string }>) {
      state.pdfUrl      = action.payload.pdfUrl;
      state.pdfFilename = action.payload.filename;
    },
    clearCart(state) {
      state.item        = null;
      state.canvasJson  = null;
      state.pdfUrl      = null;
      state.pdfFilename = null;
    },
  },
});

export const { setCartItem, updateTier, setCanvasJson, setPdfResult, clearCart } =
  cartSlice.actions;
export default cartSlice.reducer;
