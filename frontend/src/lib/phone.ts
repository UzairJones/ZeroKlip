import { useEffect, useRef } from "react";

/** The Android app around these pages (android/app/src/main/pages/phone.js). There is none in a browser and in the Windows app. */
type Phone = { ask: <T>(name: string, ...given: unknown[]) => Promise<T>; layers: (count: number) => void; close?: () => void };

export const phone = (window as unknown as { zeroklipPhone?: Phone }).zeroklipPhone;

/** What is open on top of the page, the newest last. On a phone, the Back button closes that before it leaves the page. */
const layers: (() => void)[] = [];
if (phone) phone.close = () => layers[layers.length - 1]?.();

export function useLayer(open: boolean, close: () => void) {
  const newest = useRef(close);
  newest.current = close;
  useEffect(() => {
    if (!phone || !open) return;
    const layer = () => newest.current();
    layers.push(layer);
    phone.layers(layers.length);
    return () => {
      layers.splice(layers.indexOf(layer), 1);
      phone.layers(layers.length);
    };
  }, [open]);
}
