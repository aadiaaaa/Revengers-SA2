"use client";

import * as React from "react";
import { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

export interface DropdownSubMenuItem {
  label: string;
  description: string;
  icon: React.ElementType;
  to?: string;
  onClick?: () => void;
}

export interface DropdownSubMenu {
  title: string;
  items: DropdownSubMenuItem[];
}

export interface DropdownNavItem {
  id: number;
  label: string;
  subMenus?: DropdownSubMenu[];
  link?: string;
  onClick?: () => void;
}

export interface DropdownNavigationProps {
  navItems: DropdownNavItem[];
  activePath?: string;
  onNavigate?: (to: string) => void;
  className?: string;
}

export function DropdownNavigation({
  navItems,
  activePath,
  onNavigate,
  className,
}: DropdownNavigationProps) {
  const [openMenu, setOpenMenu] = useState<string | null>(null);
  const [isHover, setIsHover] = useState<number | null>(null);
  const navId = React.useId();

  const handleSelectRoute = (
    e: React.MouseEvent,
    to?: string,
    onClick?: () => void,
  ) => {
    if (onClick) {
      e.preventDefault();
      onClick();
      setOpenMenu(null);
      return;
    }
    if (to && onNavigate && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
      e.preventDefault();
      onNavigate(to);
      setOpenMenu(null);
    }
  };

  return (
    <nav
      aria-label="Top navigation"
      className={cn("relative flex items-center", className)}
    >
      <ul className="relative flex items-center gap-0.5">
        {navItems.map((navItem) => {
          const isPathMatch = (to?: string) => {
            if (!to || !activePath) return false;
            if (activePath === to) return true;
            return to !== "/admin" && activePath.startsWith(`${to}/`);
          };
          const isRouteActive =
            isPathMatch(navItem.link) ||
            Boolean(
              navItem.subMenus?.some((sub) =>
                sub.items.some((it) => isPathMatch(it.to)),
              ),
            );
          const highlighted =
            isHover === navItem.id || openMenu === navItem.label;

          return (
            <li
              key={navItem.label}
              className="relative"
              onMouseEnter={() => setOpenMenu(navItem.label)}
              onMouseLeave={() => setOpenMenu(null)}
            >
              {navItem.link && !navItem.subMenus ? (
                <a
                  href={navItem.link}
                  onClick={(e) =>
                    handleSelectRoute(e, navItem.link, navItem.onClick)
                  }
                  onMouseEnter={() => setIsHover(navItem.id)}
                  onMouseLeave={() => setIsHover(null)}
                  className={cn(
                    "relative flex cursor-pointer items-center justify-center gap-1 px-3 py-1.5 text-xs font-medium transition-colors duration-200",
                    isRouteActive || highlighted
                      ? "text-foreground"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  <span className="relative z-10">{navItem.label}</span>
                  {(highlighted || isRouteActive) && (
                    <motion.div
                      layoutId={`${navId}-hover-bg`}
                      className={cn(
                        "absolute inset-0 size-full",
                        isRouteActive && !highlighted
                          ? "bg-accent"
                          : "bg-accent/70",
                      )}
                      style={{ borderRadius: 99 }}
                    />
                  )}
                </a>
              ) : (
                <button
                  type="button"
                  onClick={() =>
                    setOpenMenu((prev) =>
                      prev === navItem.label ? null : navItem.label,
                    )
                  }
                  onMouseEnter={() => setIsHover(navItem.id)}
                  onMouseLeave={() => setIsHover(null)}
                  aria-expanded={openMenu === navItem.label}
                  className={cn(
                    "group relative flex cursor-pointer items-center justify-center gap-1 px-3 py-1.5 text-xs font-medium transition-colors duration-200",
                    isRouteActive || highlighted
                      ? "text-foreground"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  <span className="relative z-10">{navItem.label}</span>
                  {navItem.subMenus && (
                    <ChevronDown
                      className={cn(
                        "relative z-10 h-3.5 w-3.5 transition-transform duration-300",
                        openMenu === navItem.label ? "rotate-180" : "",
                      )}
                    />
                  )}
                  {(highlighted || isRouteActive) && (
                    <motion.div
                      layoutId={`${navId}-hover-bg`}
                      className={cn(
                        "absolute inset-0 size-full",
                        isRouteActive && !highlighted
                          ? "bg-accent"
                          : "bg-accent/70",
                      )}
                      style={{ borderRadius: 99 }}
                    />
                  )}
                </button>
              )}

              <AnimatePresence>
                {openMenu === navItem.label && navItem.subMenus && (
                  <div className="absolute left-0 top-full z-50 w-auto pt-2">
                    <motion.div
                      initial={{ opacity: 0, y: 4 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: 4 }}
                      transition={{ duration: 0.16 }}
                      className="w-max border border-border bg-popover p-4 text-popover-foreground shadow-lg"
                      style={{ borderRadius: 16 }}
                    >
                      <div className="flex w-fit shrink-0 space-x-7 overflow-hidden">
                        {navItem.subMenus.map((sub) => (
                          <div className="w-full" key={sub.title}>
                            <h3 className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                              {sub.title}
                            </h3>
                            <ul className="space-y-3">
                              {sub.items.map((item) => {
                                const Icon = item.icon;
                                const isSubActive = Boolean(
                                  item.to && activePath === item.to,
                                );
                                return (
                                  <li key={item.label}>
                                    <a
                                      href={item.to ?? "#"}
                                      onClick={(e) =>
                                        handleSelectRoute(e, item.to, item.onClick)
                                      }
                                      className="group flex items-start space-x-3 rounded-lg p-1.5 -m-1.5 hover:bg-accent transition-colors"
                                    >
                                      <div
                                        className={cn(
                                          "flex size-8 shrink-0 items-center justify-center rounded-md border transition-colors duration-200",
                                          isSubActive
                                            ? "border-primary bg-primary text-primary-foreground"
                                            : "border-border bg-card text-foreground group-hover:bg-background",
                                        )}
                                      >
                                        <Icon className="h-4 w-4 flex-none" />
                                      </div>
                                      <div className="w-max leading-4">
                                        <p className="text-xs font-medium text-foreground">
                                          {item.label}
                                        </p>
                                        <p className="mt-0.5 text-[11px] text-muted-foreground transition-colors duration-200 group-hover:text-foreground">
                                          {item.description}
                                        </p>
                                      </div>
                                    </a>
                                  </li>
                                );
                              })}
                            </ul>
                          </div>
                        ))}
                      </div>
                    </motion.div>
                  </div>
                )}
              </AnimatePresence>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
