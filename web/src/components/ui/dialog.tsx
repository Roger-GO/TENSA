import { forwardRef, useState } from 'react';
import type { ComponentPropsWithoutRef, ElementRef, ReactNode } from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { cn } from '@/lib/cn';

/**
 * Dialog. Thin wrapper around Radix Dialog primitive that applies the
 * project's design tokens. Behavior (focus trap, Esc-to-close, scroll lock,
 * portal mounting) is forwarded unchanged, but for where the focus goes as a
 * dialog closes (`DialogSurface`).
 *
 * Per R18, modals are reserved for destructive confirmations and the
 * runtime-crash exception. Do not use Dialog for inspector overlays, results
 * affordances, or any non-destructive interaction — those go in the right
 * dock or as inline banners.
 */
export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogPortal = DialogPrimitive.Portal;
export const DialogClose = DialogPrimitive.Close;

export const DialogOverlay = forwardRef<
  ElementRef<typeof DialogPrimitive.Overlay>,
  ComponentPropsWithoutRef<typeof DialogPrimitive.Overlay>
>(function DialogOverlay({ className, ...props }, ref) {
  return (
    <DialogPrimitive.Overlay
      ref={ref}
      className={cn(
        'fixed inset-0 z-50',
        'bg-[color-mix(in_oklch,var(--color-foreground)_60%,transparent)]',
        'backdrop-blur-sm',
        'data-[state=open]:animate-in data-[state=closed]:animate-out',
        'data-[state=open]:fade-in-0 data-[state=closed]:fade-out-0',
        className,
      )}
      {...props}
    />
  );
});

export interface DialogContentProps extends ComponentPropsWithoutRef<
  typeof DialogPrimitive.Content
> {
  /** Optional: explicit width class override. Defaults to `max-w-lg`. */
  widthClassName?: string;
}

/** The button the menu `element` is an item of was opened with, through the menus above it. */
function menuButton(element: Element): HTMLElement | null {
  let button: HTMLElement | null = null;
  for (let from: Element = element; ; from = button) {
    const menu = from.closest('[role="menu"]')?.getAttribute('aria-labelledby');
    const next = menu ? document.getElementById(menu) : null;
    if (next === null) return button;
    button = next;
  }
}

/** The item of a menu that had the focus last, and the button of its menu. */
let lastItem: { item: Element; button: HTMLElement } | null = null;
document.addEventListener('focusin', ({ target }) => {
  const button = target instanceof Element ? menuButton(target) : null;
  lastItem = button === null ? null : { item: target as Element, button };
});

/**
 * What the focus goes back to once a dialog that opens now is closed: the control that has it,
 * or the button of the menu whose item asked for the dialog, an item that is gone by then.
 */
function controlInUse(): HTMLElement | null {
  const active = document.activeElement;
  if (active instanceof HTMLElement && active !== document.body) {
    return menuButton(active) ?? active;
  }
  return lastItem !== null && !lastItem.item.isConnected ? lastItem.button : null;
}

/**
 * The content, which is mounted as the dialog opens. Radix gives the focus back to the
 * `DialogTrigger` alone, and most dialogs here are opened by a command or a store and have none,
 * which left a keyboard user at the top of the page.
 */
export const DialogSurface = forwardRef<
  ElementRef<typeof DialogPrimitive.Content>,
  ComponentPropsWithoutRef<typeof DialogPrimitive.Content>
>(function DialogSurface({ onCloseAutoFocus, ...props }, ref) {
  const [opener] = useState(controlInUse);
  return (
    <DialogPrimitive.Content
      ref={ref}
      onCloseAutoFocus={(event) => {
        onCloseAutoFocus?.(event);
        // What the dialog did can have put the focus somewhere itself.
        const taken = document.activeElement !== null && document.activeElement !== document.body;
        if (event.defaultPrevented || taken || opener?.isConnected !== true) return;
        event.preventDefault();
        opener.focus();
      }}
      {...props}
    />
  );
});

export const DialogContent = forwardRef<
  ElementRef<typeof DialogPrimitive.Content>,
  DialogContentProps
>(function DialogContent({ className, widthClassName = 'max-w-lg', children, ...props }, ref) {
  return (
    <DialogPortal>
      <DialogOverlay />
      <DialogSurface
        ref={ref}
        className={cn(
          'fixed top-1/2 left-1/2 z-50 w-full -translate-x-1/2 -translate-y-1/2',
          widthClassName,
          'border-border bg-background text-foreground rounded-[var(--radius-lg)] border shadow-lg',
          'p-6',
          'duration-[var(--duration-base)] ease-[var(--ease-out-spring)]',
          'data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=open]:fade-in-0 data-[state=closed]:fade-out-0',
          'data-[state=open]:zoom-in-95 data-[state=closed]:zoom-out-95',
          'focus:outline-none',
          className,
        )}
        {...props}
      >
        {children}
      </DialogSurface>
    </DialogPortal>
  );
});

export function DialogHeader({
  className,
  ...props
}: {
  className?: string;
  children?: ReactNode;
}) {
  return <div className={cn('flex flex-col gap-1.5 text-left', className)} {...props} />;
}

export function DialogFooter({
  className,
  ...props
}: {
  className?: string;
  children?: ReactNode;
}) {
  return <div className={cn('mt-6 flex flex-row justify-end gap-2', className)} {...props} />;
}

export const DialogTitle = forwardRef<
  ElementRef<typeof DialogPrimitive.Title>,
  ComponentPropsWithoutRef<typeof DialogPrimitive.Title>
>(function DialogTitle({ className, ...props }, ref) {
  return (
    <DialogPrimitive.Title
      ref={ref}
      className={cn('text-lg leading-none font-semibold tracking-tight', className)}
      {...props}
    />
  );
});

export const DialogDescription = forwardRef<
  ElementRef<typeof DialogPrimitive.Description>,
  ComponentPropsWithoutRef<typeof DialogPrimitive.Description>
>(function DialogDescription({ className, ...props }, ref) {
  return (
    <DialogPrimitive.Description
      ref={ref}
      className={cn('text-muted-foreground text-sm', className)}
      {...props}
    />
  );
});
