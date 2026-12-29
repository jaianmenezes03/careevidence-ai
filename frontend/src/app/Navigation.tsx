import { ListIcon } from "@phosphor-icons/react";
import { useRef, useState } from "react";
import { Link, NavLink } from "react-router";

import { Button } from "../shared/ui/Button";
import { cn } from "../shared/ui/cn";
import { Drawer } from "../shared/ui/Drawer";
import { navigation, type NavigationGroup } from "./screens";

interface NavigationProps {
  current: NavigationGroup | undefined;
}

/** Not a NavLink: the landing page is not a parent of every screen in its group. */
const currentMark = (active: boolean) => (active ? { "aria-current": "true" as const } : {});

export function MainNavigation({ current }: NavigationProps) {
  return (
    <nav aria-label="Main" className="hidden self-stretch compact:flex compact:gap-2">
      {navigation.map((group) => (
        <Link
          key={group.label}
          to={group.landing}
          {...currentMark(group === current)}
          className={cn(
            "flex min-h-11 items-center border-b-2 border-transparent px-4 text-secondary -outline-offset-2 hover:text-ink",
            group === current && "border-forest font-semibold text-ink",
          )}
        >
          {group.label}
        </Link>
      ))}
    </nav>
  );
}

export function GroupNavigation({ current }: NavigationProps) {
  if (!current?.links.length) return null;
  return (
    <nav aria-label={current.label} className="flex flex-wrap gap-x-1">
      {current.links.map((link) => (
        <NavLink
          key={link.to}
          to={link.to}
          className={({ isActive }) =>
            cn(
              "flex min-h-11 items-center rounded-sm px-3 text-secondary -outline-offset-2 hover:text-ink",
              isActive && "bg-sage font-semibold text-ink",
            )
          }
        >
          {link.label}
        </NavLink>
      ))}
    </nav>
  );
}

export function MobileMenu({ current, onNavigate }: NavigationProps & { onNavigate: () => void }) {
  const [open, setOpen] = useState(false);
  const navigated = useRef(false);
  return (
    <Drawer
      open={open}
      onOpenChange={setOpen}
      onCloseAutoFocus={(event) => {
        if (!navigated.current) return;
        // The user chose a screen, so focus goes there and not back to the menu button.
        navigated.current = false;
        event.preventDefault();
        onNavigate();
      }}
      trigger={
        <Button className="min-h-11 compact:hidden">
          <ListIcon aria-hidden weight="duotone" size={20} />
          Menu
        </Button>
      }
      title="Menu"
      description="Go to another area"
    >
      <nav aria-label="Main">
        <ul className="flex flex-col">
          {navigation.map((group) => (
            <li key={group.label}>
              <Link
                to={group.landing}
                {...currentMark(group === current)}
                onClick={() => {
                  navigated.current = true;
                  setOpen(false);
                }}
                className={cn(
                  "flex min-h-11 items-center rounded-sm px-3 text-secondary hover:text-ink",
                  group === current && "bg-sage font-semibold text-ink",
                )}
              >
                {group.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </Drawer>
  );
}
