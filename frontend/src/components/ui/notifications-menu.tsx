"use client";

import * as React from "react";
import { Bell, CheckCheck } from "lucide-react";

import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";

export interface NotificationMenuItem {
  id: string | number;
  category: "alert" | "incident" | "notice" | "verified";
  user: {
    name: string;
    avatar?: string;
    fallback: string;
  };
  action: string;
  target?: string;
  content?: string;
  timestamp: string;
  timeAgo?: string;
  isRead: boolean;
  severity?: "critical" | "high" | "medium" | "low" | "info";
  actionLabel?: string;
  onAction?: () => void;
}

export interface NotificationsMenuProps {
  title?: string;
  notifications?: NotificationMenuItem[];
  onMarkAllRead?: () => void;
  emptyText?: string;
  className?: string;
}

function NotificationRow({
  notification,
}: {
  notification: NotificationMenuItem;
}) {
  return (
    <div className="w-full py-3.5 first:pt-0 last:pb-0">
      <div className="flex gap-3">
        <Avatar className="size-9 shrink-0">
          {notification.user.avatar ? (
            <AvatarImage
              src={notification.user.avatar}
              alt={`${notification.user.name} avatar`}
              className="object-cover ring-1 ring-border"
            />
          ) : null}
          <AvatarFallback>{notification.user.fallback}</AvatarFallback>
        </Avatar>

        <div className="min-w-0 flex-1 space-y-1.5">
          <div>
            <div className="flex items-start justify-between gap-2">
              <div className="text-xs leading-snug text-foreground">
                <span className="font-semibold">{notification.user.name}</span>{" "}
                <span className="text-muted-foreground">{notification.action}</span>
                {notification.target ? (
                  <>
                    {" "}
                    <span className="font-mono font-medium text-foreground">
                      {notification.target}
                    </span>
                  </>
                ) : null}
              </div>
              <div className="flex shrink-0 items-center gap-1.5 pt-0.5">
                {notification.severity && (
                  <Badge
                    variant={
                      notification.severity === "critical" ||
                      notification.severity === "high"
                        ? "destructive"
                        : notification.severity === "medium"
                          ? "warning"
                          : "secondary"
                    }
                    className="px-1.5 py-0 text-[10px] uppercase"
                  >
                    {notification.severity}
                  </Badge>
                )}
                {!notification.isRead && (
                  <span
                    className="size-1.5 rounded-full bg-emerald-500"
                    aria-label="Unread notice"
                  />
                )}
              </div>
            </div>
            <div className="mt-0.5 flex items-center justify-between gap-2 font-mono text-[11px] text-muted-foreground">
              <span>{notification.timestamp}</span>
              {notification.timeAgo && <span>{notification.timeAgo}</span>}
            </div>
          </div>

          {notification.content && (
            <div className="rounded-lg border border-border bg-muted/60 p-2.5 text-xs leading-relaxed text-foreground">
              {notification.content}
            </div>
          )}

          {notification.actionLabel && notification.onAction && (
            <div className="pt-0.5">
              <Button
                variant="outline"
                size="sm"
                onClick={notification.onAction}
                className="h-7 text-xs"
              >
                {notification.actionLabel}
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function NotificationsMenu({
  title = "Notifications & Notices",
  notifications = [],
  onMarkAllRead,
  emptyText = "No notifications recorded.",
  className,
}: NotificationsMenuProps) {
  const [activeTab, setActiveTab] = React.useState<string>("all");

  const alertCount = notifications.filter(
    (n) => n.category === "alert" || n.category === "incident",
  ).length;
  const unreadCount = notifications.filter((n) => !n.isRead).length;

  const filteredNotifications = React.useMemo(() => {
    switch (activeTab) {
      case "alerts":
        return notifications.filter(
          (n) => n.category === "alert" || n.category === "incident",
        );
      case "unread":
        return notifications.filter((n) => !n.isRead);
      default:
        return notifications;
    }
  }, [notifications, activeTab]);

  return (
    <Card
      className={cn(
        "flex w-full flex-col gap-4 p-4 sm:p-5 shadow-none",
        className,
      )}
    >
      <CardHeader className="p-0 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm leading-none font-semibold tracking-tight text-foreground">
            {title}
          </h3>
          {onMarkAllRead && unreadCount > 0 && (
            <Button
              variant="ghost"
              size="sm"
              onClick={onMarkAllRead}
              className="h-7 px-2 text-xs text-muted-foreground"
            >
              <CheckCheck className="h-3.5 w-3.5" />
              Mark read
            </Button>
          )}
        </div>

        <Tabs
          value={activeTab}
          onValueChange={setActiveTab}
          className="w-full flex-col justify-start"
        >
          <TabsList className="h-9 w-full justify-start">
            <TabsTrigger value="all" className="gap-1.5 text-xs">
              All
              <Badge variant="secondary" className="px-1.5 py-0 text-[10px]">
                {notifications.length}
              </Badge>
            </TabsTrigger>
            <TabsTrigger value="alerts" className="gap-1.5 text-xs">
              Alerts
              <Badge variant="secondary" className="px-1.5 py-0 text-[10px]">
                {alertCount}
              </Badge>
            </TabsTrigger>
            <TabsTrigger value="unread" className="gap-1.5 text-xs">
              Unread
              <Badge variant="secondary" className="px-1.5 py-0 text-[10px]">
                {unreadCount}
              </Badge>
            </TabsTrigger>
          </TabsList>
        </Tabs>
      </CardHeader>

      <CardContent className="p-0">
        <div className="max-h-80 space-y-0 divide-y divide-dashed divide-border overflow-y-auto pr-1">
          {filteredNotifications.length > 0 ? (
            filteredNotifications.map((notification) => (
              <NotificationRow
                key={notification.id}
                notification={notification}
              />
            ))
          ) : (
            <div className="flex flex-col items-center justify-center space-y-2.5 py-10 text-center">
              <div className="rounded-full bg-muted p-3">
                <Bell className="h-5 w-5 text-muted-foreground" />
              </div>
              <p className="text-xs font-medium text-muted-foreground">{emptyText}</p>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

export const Component = NotificationsMenu;
